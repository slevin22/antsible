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
// The organization's public artifacts, tied to no project, drawn as one more entry of the list
// (#public): each version has a link that downloads it without signing in.
let shared       = null;


// =============================================================================
// Helpers
// =============================================================================

const chosen = () => (location.hash === "#public" ? shared
  : projects.find((item) => item.slug === decodeURIComponent(location.hash.slice(1))) ?? null);

// A public version's link, as an address anyone can open.
const linkOf = (row) => new URL(`shared/${row.link}`, location.href).href;

function copyLinkButton(row) {
  const copy = element("button", "button small-button", "Copy link");
  copy.type  = "button";
  copy.title = `Copy the link that downloads ${row.name} ${row.version}, for anyone who has it`;
  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(linkOf(row));
      setText(copy, "Copied");
    } catch {
      // No clipboard (an address that is not https, say): show it to copy by hand.
      window.prompt("Copy this link:", linkOf(row));
    }
    setTimeout(() => setText(copy, "Copy link"), 1500);
  });
  return copy;
}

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
  const rows = shared ? [listRow({ href: "#public", name: "Public", mark: statusShape(shared.artifacts.length ? "ok" : null),
                                   detail: shared.artifacts.length ? `${plural(shared.artifacts.length, "artifact")}, by link` : "None yet",
                                   title: "Files for anyone with their link, tied to no project" })] : [];
  rows[0]?.setAttribute("aria-current", String(chosen() === shared));
  page.projects.replaceChildren(...rows, ...projects.map((project) => {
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
  const isPublic = project === shared;
  if (isPublic) setText(page["project-name"], "Public artifacts");
  else {
    const link = element("a", "", project.name);
    link.href  = `projects.html${inOrganization("", organization)}#${encodeURIComponent(project.slug)}`;
    page["project-name"].replaceChildren(link);
  }
  fillOptions(page["artifact-names"], project.artifacts.map((item) => item.name));
  const versions = project.artifacts.flatMap((item) => item.versions.map((version) => ({ ...version, name: item.name })));
  dataTable(page.artifacts, versions, {
    id: isPublic ? "public-artifacts" : "artifacts", search: "Find versions", noun: "version", sort: "at", down: true,
    empty: isPublic ? "No public artifacts yet. Upload a file to get a link anyone can download it from."
      : "Nothing kept for this project yet.",
    howTo: isPublic ? "artifacts/public-artifacts" : "artifacts/files-kept-for-runs", noMatch: "No version matches these filters.",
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
      ...(isPublic ? [] : [{ key: "used_by", label: "Used by", value: (row) => (row.used_by ?? []).map((user) => user.name),
                             sortValue: (row) => (row.used_by ?? []).length, render: (row) => usedByChip(project, row) }]),
    ],
    filters: [{ key: "name", label: "Artifact", kind: "select", all: "Every artifact",
                options: (rows) => [...new Set(rows.map((row) => row.name))].sort().map((name) => [name, name]),
                match: (row, value) => row.name === value }],
    // Copy link stays in view at the right, for every member; the rest for those who may change them.
    actions: project.can_upload || isPublic ? (row) => {
      const copy = isPublic && row.link ? [copyLinkButton(row)] : [];
      if (!project.can_upload) return copy;
      const remove = element("button", "button small-button", "Remove…");
      remove.type  = "button";
      remove.title = `Remove ${row.name} ${row.version}`;
      remove.addEventListener("click", async () => {
        const yes = await confirmAction(`Remove ${row.name} ${row.version}?`,
          isPublic ? "Its link stops working. This cannot be undone." : "Runs that ask for this version will fail. This cannot be undone.",
          "Remove", "Keep it");
        if (!yes) return;
        const result = await send("api/artifacts/delete", { org: organization, project: project.slug, name: row.name, version: row.version });
        if (result.ok) await refresh();
      });
      if (!isPublic) return [remove];
      // A new link for a version whose link went somewhere it should not have.
      const relink = element("button", "button small-button", "New link…");
      relink.type  = "button";
      relink.title = `Give ${row.name} ${row.version} a new link; the old one stops working`;
      relink.addEventListener("click", async () => {
        const yes = await confirmAction(`New link for ${row.name} ${row.version}?`,
          "The link it has now stops working at once; anyone who needs it gets the new one from you.", "New link", "Keep this one", false);
        if (!yes) return;
        const result = await send("api/artifacts/new-link", { org: organization, name: row.name, version: row.version });
        if (result.ok) await refresh();
      });
      return [...copy, relink, remove];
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
  const found = await fetchJson(inOrganization("api/artifacts", organization));
  projects = found.projects;
  shared   = found.public ? { ...found.public, slug: "", name: "Public" } : null;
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
