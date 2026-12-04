// The Artifacts page: each project's versioned files, kept for its runs. Upload a version (it
// streams to the server, which works out its SHA-256), download one, or remove one.

// =============================================================================
// Imports
// =============================================================================

import { drawBackdrops }                                     from "./backdrop.js";
import { confirmAction }                                     from "./confirm.js";
import { dataTable }                                         from "./datatable.js";
import { element, setText, pageParts, fillOptions }          from "./dom.js";
import { listRow }                                           from "./listrow.js";
import { popup }                                             from "./popup.js";
import { sizeText, plural, dateText }                        from "./format.js";
import { drawNavbar }                                        from "./navbar.js";
import { chosenOrganization, inOrganization, readOrganizations } from "./orgs.js";
import { startPanels }                                       from "./panels.js";
import { fetchJson, send }                                   from "./session.js";
import { statusShape }                                       from "./shapes.js";


// =============================================================================
// Constants
// =============================================================================

const page = pageParts(["count", "projects", "project-name", "upload-open", "upload-form", "upload-name", "upload-version",
   "upload-file", "upload-note", "upload-progress", "upload-said", "upload-close", "artifacts",
   "artifact-names"]);

let organization = "";
let projects     = [];


// =============================================================================
// Helpers
// =============================================================================

const chosen = () => projects.find((item) => item.slug === decodeURIComponent(location.hash.slice(1))) ?? null;

const when = (iso) => dateText(iso);

// The templates that use a version, in a pop-up: each linked to its Launch page, with how it
// uses it (its runs read it, or its playbook names it).
let usersBox = null;
const usersHolder = element("div", "artifact-users");

function usedByChip(project, row) {
  const users = row.used_by ?? [];
  if (!users.length) return element("span", "small muted", "None");
  const chip = element("button", "chip", plural(users.length, "template"));
  chip.type  = "button";
  chip.title = `The templates that use ${row.name} ${row.version}`;
  chip.addEventListener("click", () => {
    const list = element("ul", "artifact-users-list");
    list.append(...users.map((user) => {
      const item = element("li");
      const link = element("a", "", user.name);
      link.href  = `launch.html${inOrganization("", organization)}#${encodeURIComponent(project.slug)}/${encodeURIComponent(user.slug)}`;
      link.title = `Open ${user.name} on Launch`;
      item.append(link, element("span", "small muted", user.how === "run" ? " · its runs read this version"
        : " · its playbook names it"));
      return item;
    }));
    usersHolder.replaceChildren(element("h2", "", `${row.name} ${row.version}`),
      element("p", "small muted", `Used by ${plural(users.length, "template")} of ${project.name}.`), list);
    usersBox ??= popup(usersHolder, { label: "Templates that use it" });
    usersBox.open();
  });
  return chip;
}


// =============================================================================
// Drawing
// =============================================================================

function drawProjects() {
  setText(page.count, `${plural(projects.length, "project")}`);
  page.projects.replaceChildren(...projects.map((project) => {
    const count = project.artifacts.length;
    const row = listRow({ href: `#${encodeURIComponent(project.slug)}`, name: project.name, mark: statusShape(count ? "ok" : null),
                          detail: count ? `${plural(count, "artifact")}` : "None yet",
                          title: `${project.name}'s versioned files` });
    row.setAttribute("aria-current", String(project === chosen()));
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
  fillOptions(page["artifact-names"], project.artifacts.map((item) => item.name));
  const versions = project.artifacts.flatMap((item) => item.versions.map((version) => ({ ...version, name: item.name })));
  dataTable(page.artifacts, versions, {
    id: "artifacts", search: "Find versions", noun: "version", sort: "at", down: true,
    empty: "Nothing kept for this project yet.", howTo: "artifacts/files-kept-for-runs", noMatch: "No version matches these filters.",
    rowKey: (row) => `${row.name}@${row.version}`,
    columns: [
      { key: "name", label: "Artifact", value: (row) => row.name, className: "mono", fixed: true },
      { key: "version", label: "Version", value: (row) => row.version, className: "mono" },
      { key: "file", label: "File", value: (row) => row.file, render: (row) => {
        const download = element("a", "mono", row.file);
        download.href = inOrganization(`api/artifacts/file?project=${encodeURIComponent(project.slug)}&name=${encodeURIComponent(row.name)}&version=${encodeURIComponent(row.version)}`, organization);
        download.setAttribute("download", row.file);
        download.title = `Download ${row.file}`;
        return download;
      } },
      { key: "size", label: "Size", value: (row) => row.size, render: (row) => sizeText(row.size), className: "small" },
      { key: "sha256", label: "SHA-256", shown: false, value: (row) => row.sha256, render: (row) => {
        const sum = element("span", "mono small", `${row.sha256.slice(0, 16)}…`);
        sum.title = row.sha256;
        return sum;
      } },
      { key: "at", label: "Kept", value: (row) => row.at, render: (row) => when(row.at), className: "small" },
      { key: "by", label: "By", value: (row) => row.by, className: "small" },
      { key: "note", label: "Note", value: (row) => row.note ?? "", className: "small muted" },
      { key: "last_read", label: "Last accessed", value: (row) => row.last_read ?? "", searched: false,
        render: (row) => (row.last_read ? when(row.last_read) : element("span", "muted", "Never")), className: "small" },
      { key: "used_by", label: "Used by", value: (row) => (row.used_by ?? []).map((user) => user.name),
        sortValue: (row) => (row.used_by ?? []).length, render: (row) => usedByChip(project, row) },
    ],
    filters: [{ key: "name", label: "Artifact", kind: "select", all: "Every artifact",
                options: (rows) => [...new Set(rows.map((row) => row.name))].sort().map((name) => [name, name]),
                match: (row, value) => row.name === value }],
    actions: project.can_upload ? (row) => {
      const remove = element("button", "button small-button", "Remove…");
      remove.type  = "button";
      remove.title = `Remove ${row.name} ${row.version}`;
      remove.addEventListener("click", async () => {
        const yes = await confirmAction(`Remove ${row.name} ${row.version}?`,
          "Runs that ask for this version will fail. This cannot be undone.", "Remove", "Keep it");
        if (!yes) return;
        const result = await send("api/artifacts/delete", { org: organization, project: project.slug, name: row.name, version: row.version });
        if (result.ok) await refresh();
      });
      return [remove];
    } : undefined,
  });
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
