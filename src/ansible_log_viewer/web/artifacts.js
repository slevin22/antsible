// The Artifacts page: each project's versioned files, kept for its runs. Upload a version (it
// streams to the server, which works out its SHA-256), download one, or remove one.

// =============================================================================
// Imports
// =============================================================================

import { drawBackdrops }                                     from "./backdrop.js";
import { confirmAction }                                     from "./confirm.js";
import { element, setText }                                  from "./dom.js";
import { sizeText }                                          from "./format.js";
import { drawNavbar }                                        from "./navbar.js";
import { chosenOrganization, inOrganization, readOrganizations } from "./orgs.js";
import { startPanels }                                       from "./panels.js";
import { goToLogin, send }                                   from "./session.js";
import { statusShape }                                       from "./shapes.js";


// =============================================================================
// Constants
// =============================================================================

const page = Object.fromEntries(
  ["count", "projects", "project-name", "upload-open", "upload-form", "upload-name", "upload-version",
   "upload-file", "upload-note", "upload-progress", "upload-said", "upload-close", "artifacts",
   "artifact-names"].map((id) => [id, document.getElementById(id)]));

let organization = "";
let projects     = [];


// =============================================================================
// Helpers
// =============================================================================

async function fetchJson(path) {
  const response = await fetch(path);
  if (response.status === 401) goToLogin(`artifacts.html${location.search}`);
  if (!response.ok) throw new Error(String(response.status));
  return response.json();
}

const chosen = () => projects.find((item) => item.slug === decodeURIComponent(location.hash.slice(1))) ?? null;

function when(iso) {
  return new Date(iso).toLocaleString([], { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}


// =============================================================================
// Drawing
// =============================================================================

function drawProjects() {
  setText(page.count, `${projects.length} project${projects.length === 1 ? "" : "s"}`);
  page.projects.replaceChildren(...projects.map((project) => {
    const row  = element("a", "home-run file-row");
    row.href   = `#${encodeURIComponent(project.slug)}`;
    row.setAttribute("aria-current", String(project === chosen()));
    const text = element("span", "home-run-text");
    const count = project.artifacts.length;
    text.append(element("span", "home-run-name", project.name), element("span", "small muted", count ? `${count} artifact${count === 1 ? "" : "s"}` : "None yet"));
    row.append(statusShape(count ? "ok" : null), text, element("span"));
    return row;
  }));
}

function drawProject() {
  drawProjects();
  const project = chosen();
  page["upload-open"].hidden = !project?.can_upload;
  page["upload-form"].hidden = true;
  if (!project) {
    setText(page["project-name"], projects.length ? "Choose a project" : "No projects yet");
    page.artifacts.replaceChildren();
    return;
  }
  const link = element("a", "", project.name);
  link.href  = `projects.html${inOrganization("", organization)}#${encodeURIComponent(project.slug)}`;
  page["project-name"].replaceChildren(link);
  page["artifact-names"].replaceChildren(...project.artifacts.map((item) => { const option = element("option"); option.value = item.name; return option; }));
  page.artifacts.replaceChildren(...(project.artifacts.length ? project.artifacts.map((item) => {
    const block = element("section", "artifact-block");
    block.append(element("h3", "mono", item.name));
    const table = element("table", "host-table artifact-table");
    const head = element("tr");
    head.append(...["Version", "File", "Size", "SHA-256", "Kept", ""].map((title) => element("th", "", title)));
    const body = element("tbody");
    for (const version of item.versions) {
      const row = element("tr");
      const download = element("a", "mono", version.file);
      download.href = inOrganization(`api/artifacts/file?project=${encodeURIComponent(project.slug)}&name=${encodeURIComponent(item.name)}&version=${encodeURIComponent(version.version)}`, organization);
      download.setAttribute("download", version.file);
      const sum = element("td", "mono small", `${version.sha256.slice(0, 16)}…`);
      sum.title = version.sha256;
      const kept = element("td", "small", `${when(version.at)} · ${version.by}`);
      if (version.note) kept.append(element("span", "muted", ` · ${version.note}`));
      const actions = element("td");
      if (project.can_upload) {
        const remove = element("button", "button small-button", "Remove");
        remove.type = "button";
        remove.addEventListener("click", async () => {
          const yes = await confirmAction(`Remove ${item.name} ${version.version}?`,
            "Runs that ask for this version will fail. This cannot be undone.", "Remove", "Keep it");
          if (!yes) return;
          const result = await send("api/artifacts/delete", { org: organization, project: project.slug, name: item.name, version: version.version });
          if (result.ok) await refresh();
        });
        actions.append(remove);
      }
      const name = element("td");
      name.append(download);
      row.append(element("td", "mono", version.version), name, element("td", "small", sizeText(version.size)), sum, kept, actions);
      body.append(row);
    }
    const thead = element("thead");
    thead.append(head);
    table.append(thead, body);
    block.append(table);
    return block;
  }) : [element("p", "empty", "Nothing kept for this project yet.")]));
}


// =============================================================================
// Uploading
// =============================================================================

function upload(event) {
  event.preventDefault();
  const project = chosen();
  const file = page["upload-file"].files[0];
  if (!project || !file) return;
  const query = new URLSearchParams({ org: organization, project: project.slug, name: page["upload-name"].value.trim(),
                                      version: page["upload-version"].value.trim(), file: file.name, note: page["upload-note"].value });
  const request = new XMLHttpRequest();
  request.open("POST", `api/artifacts/upload?${query}`);
  request.setRequestHeader("X-Antsible", "1");
  request.setRequestHeader("Content-Type", "application/octet-stream");
  page["upload-progress"].hidden = false;
  request.upload.addEventListener("progress", (progress) => {
    if (progress.lengthComputable) page["upload-progress"].value = progress.loaded / progress.total;
  });
  request.addEventListener("load", async () => {
    page["upload-progress"].hidden = true;
    let body = {};
    try { body = JSON.parse(request.responseText); } catch { /* not JSON */ }
    if (request.status === 201) {
      setText(page["upload-said"], `Kept ${body.name} ${body.version}, sha256 ${body.sha256}.`);
      page["upload-form"].reset();
      await refresh();
      page["upload-form"].hidden = false;
    } else setText(page["upload-said"], body.error ?? `The server said ${request.status}.`);
  });
  request.addEventListener("error", () => {
    page["upload-progress"].hidden = true;
    setText(page["upload-said"], "The upload could not reach the server.");
  });
  setText(page["upload-said"], "Uploading…");
  request.send(file);
}


// =============================================================================
// Loading
// =============================================================================

async function refresh() {
  projects = (await fetchJson(inOrganization("api/artifacts", organization))).projects;
  if (!location.hash && projects.length) history.replaceState(history.state, "", `#${encodeURIComponent(projects[0].slug)}`);
  drawProject();
}

async function start() {
  drawNavbar("artifacts");
  startPanels("artifacts");
  drawBackdrops();
  organization = chosenOrganization((await readOrganizations()).organizations);
  page["upload-open"].addEventListener("click", () => { page["upload-form"].hidden = false; page["upload-name"].focus(); });
  page["upload-close"].addEventListener("click", () => { page["upload-form"].hidden = true; });
  page["upload-form"].addEventListener("submit", upload);
  addEventListener("hashchange", drawProject);
  await refresh();
}

start().catch((error) => setText(page.count, `Artifacts could not be read: ${error.message}`));
