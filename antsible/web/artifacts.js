// The Artifacts page: each project's versioned files, kept for its runs. Upload a version (it
// streams to the server, which works out its SHA-256), download one, or remove one.

// =============================================================================
// Imports
// =============================================================================

import { countText, removeWords }                           from "./artifacttext.js";
import { drawBackdrops }                                     from "./backdrop.js";
import { confirmAction }                                     from "./confirm.js";
import { dataTable }                                         from "./datatable.js";
import { bulkOutcome }                                       from "./removal.js";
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
   "artifact-names",
   "link-box", "link-label", "link-text", "link-said"]);

let organization = "";
let projects     = [];
// The organization's public artifacts, tied to no project, drawn as one more entry of the list
// (#public): each version has a link that downloads it without signing in.
let shared       = null;
let linkTimer    = 0;
let linkHash     = "";


// =============================================================================
// Helpers
// =============================================================================

const chosen = () => (location.hash === "#public" ? shared
  : projects.find((item) => item.slug === decodeURIComponent(location.hash.slice(1))) ?? null);

// A public version's link, as an address anyone can open.
const linkOf = (row) => new URL(`shared/${row.link}`, location.href).href;

// The link of the version last chosen, in a field that can be selected and pasted from, since
// the clipboard is not always there; ``said`` is the brief note beside it ("Copied").
function showLink(row, said = "", hash = location.hash) {
  linkHash = hash;
  page["link-box"].hidden = false;
  setText(page["link-label"], `Link for ${versionName(row)}`);
  page["link-text"].value = linkOf(row);
  setText(page["link-said"], said);
  clearTimeout(linkTimer);
  if (said) linkTimer = setTimeout(() => setText(page["link-said"], ""), 3000);
}

function copyLinkButton(row) {
  const copy = element("button", "button small-button", "Copy link");
  copy.type  = "button";
  copy.title = `Copy the link that downloads ${row.name} ${row.version}, for anyone who has it`;
  copy.addEventListener("click", async () => {
    let copied = false;
    try {
      await navigator.clipboard.writeText(linkOf(row));
      copied = true;
    } catch { /* No clipboard (an address that is not https, say): the field is there to copy by hand. */ }
    showLink(row, copied ? "Copied" : "Select the link and copy it.");
    if (!copied) { page["link-text"].focus(); page["link-text"].select(); }
    setText(copy, copied ? "Copied" : "Copy link");
    setTimeout(() => setText(copy, "Copy link"), 1500);
  });
  return copy;
}

function publishButton(project, row) {
  const publish = element("button", "button small-button", "Make public");
  publish.type  = "button";
  publish.title = `Put a copy of ${versionName(row)} among the public artifacts, which gives it a link`;
  publish.addEventListener("click", () => makePublic(project, row));
  return publish;
}

// Put a copy of a project's version among the public artifacts, under a name the person
// chooses, which gives it a link; that link is shown to copy.
async function makePublic(project, row) {
  const name = element("input", "field mono");
  name.value = row.name;
  name.spellcheck = false;
  name.setAttribute("aria-label", "Public name");
  const label  = element("label", "form-field");
  label.append(element("span", "name", "Public name"), name);
  const detail = element("div");
  detail.append(element("p", "small muted", `A copy of ${project.name}'s ${versionName(row)} goes among the public artifacts, with a link that downloads it without signing in. The original stays where it is.`), label);
  if (!await confirmAction(`Make ${versionName(row)} public?`, detail, "Make public", "Cancel", false)) return;
  const result = await send("api/artifacts/make-public", { org: organization, project: project.slug, name: row.name, version: row.version, public_name: name.value.trim() });
  if (!result.ok) {
    setText(page.count, result.body.error ?? "It could not be made public.");
    return;
  }
  const made = result.body;
  // Go to Public, where the new version is, with its link shown.
  showLink(made, "", "#public");
  location.hash = "#public";
  await refresh();
  setText(page.count, `${versionName(made)} is public; its link is below.`);
}

// Several versions at once: the ones ticked, named in a confirmation (cap at 20), and one
// request each; what went and why the rest did not is said in the status line.
const versionName = (row) => `${row.name} ${row.version}`;

function versionList(rows) {
  const list = element("ul", "small removal-list");
  list.append(...rows.slice(0, 20).map((row) => element("li", "", versionName(row))));
  if (rows.length > 20) list.append(element("li", "muted", `and ${rows.length - 20} more`));
  return list;
}

async function eachVersion(rows, ask) {
  const refused = [];
  let done = 0;
  for (const row of rows) {
    const result = await ask(row);
    if (result.ok) done += 1;
    else refused.push(`${versionName(row)}: ${result.body.error ?? "refused"}`);
  }
  return { done, refused };
}

// The page's status line is redrawn with every refresh, so say what happened after it.
async function reportAfter(text) {
  await refresh();
  setText(page.count, text);
}

// Download each ticked version by following its own link in turn.
async function downloadVersions(rows) {
  const project = chosen();
  if (rows.length >= 5 && !await confirmAction(`Download ${plural(rows.length, "version")}?`, versionList(rows),
                                                `Download ${plural(rows.length, "file")}`, "Cancel", false)) return false;
  for (const row of rows) {
    const link = element("a");
    link.href  = inOrganization(`api/artifacts/file?project=${encodeURIComponent(project.slug)}&name=${encodeURIComponent(row.name)}&version=${encodeURIComponent(row.version)}`, organization);
    link.setAttribute("download", row.file);
    document.body.append(link);
    link.click();
    link.remove();
    await new Promise((resolve) => setTimeout(resolve, 300));
  }
  setText(page.count, `Downloading ${plural(rows.length, "file")}.`);
  return true;
}

async function removeVersions(rows, skipped) {
  const project  = chosen();
  const isPublic = project === shared;
  const detail   = element("div");
  detail.append(versionList(rows), element("p", "small muted",
    removeWords(rows, isPublic)));
  if (!await confirmAction(`Remove ${plural(rows.length, "version")}?`, detail, `Remove ${plural(rows.length, "version")}`, "Keep them")) return false;
  const { done, refused } = await eachVersion(rows, (row) => send("api/artifacts/delete", { org: organization, project: project.slug, name: row.name, version: row.version }));
  await reportAfter(bulkOutcome(`Removed ${plural(done, "version")}.`, "version", [[skipped, "not yours to remove"], [refused.length, `refused (${refused.join("; ")})`]]));
  return true;
}

// Every ticked public version's link, one to a line.
async function copyLinks(rows) {
  const text = rows.map(linkOf).join("\n");
  try {
    await navigator.clipboard.writeText(text);
    setText(page.count, `Copied ${plural(rows.length, "link")}.`);
  } catch {
    // No clipboard: the last link is in the field; the rest are in a prompt to copy by hand.
    window.prompt("Copy these links:", text);
  }
  return true;
}

async function newLinks(rows, skipped) {
  const detail = element("div");
  detail.append(versionList(rows), element("p", "small muted", "The links they have now stop working at once; anyone who needs them gets the new ones from you."));
  if (!await confirmAction(`New ${rows.length === 1 ? "link" : "links"} for ${plural(rows.length, "version")}?`, detail, "New links", "Keep these", false)) return false;
  const { done, refused } = await eachVersion(rows, (row) => send("api/artifacts/new-link", { org: organization, name: row.name, version: row.version }));
  await reportAfter(bulkOutcome(`Gave ${plural(done, "version")} a new link.`, "version", [[skipped, "not public, or not yours to change"], [refused.length, `refused (${refused.join("; ")})`]]));
  return true;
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
                                   detail: shared.artifacts.length ? `${countText(shared.artifacts)}, by link` : "None yet",
                                   title: "Files for anyone with their link, tied to no project" })] : [];
  rows[0]?.setAttribute("aria-current", String(chosen() === shared));
  page.projects.replaceChildren(...rows, ...projects.map((project) => {
    const count = project.artifacts.length;
    const row = listRow({ href: `#${encodeURIComponent(project.slug)}`, name: project.name, mark: statusShape(count ? "ok" : null),
                          detail: count ? countText(project.artifacts) : "None yet",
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
  if (location.hash !== linkHash) page["link-box"].hidden = true;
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
      { key: "by", label: "By", shown: false, value: (row) => row.by, className: "small" },
      { key: "note", label: "Note", shown: false, value: (row) => row.note ?? "", className: "small muted" },
      { key: "last_read", label: "Last accessed", shown: false, value: (row) => row.last_read ?? "", searched: false,
        render: (row) => (row.last_read ? when(row.last_read) : element("span", "muted", "Never")), className: "small" },
      ...(isPublic ? [] : [{ key: "used_by", label: "Used by", value: (row) => (row.used_by ?? []).map((user) => user.name),
                             sortValue: (row) => (row.used_by ?? []).length, render: (row) => usedByChip(project, row) }]),
    ],
    filters: [{ key: "name", label: "Artifact", kind: "select", all: "Every artifact",
                options: (rows) => [...new Set(rows.map((row) => row.name))].sort().map((name) => [name, name]),
                match: (row, value) => row.name === value }],
    select: {
      label: versionName,
      actions: [
        { text: "Download", title: "Download the ticked versions' files, one after another", allowed: () => true, run: downloadVersions },
        ...(isPublic ? [
          { text: "Copy links", title: "Copy the links of the ticked versions, one to a line", allowed: (row) => Boolean(row.link), run: copyLinks },
          ...(project.can_upload ? [{ text: "New link", title: "Give each ticked version a new link; the old ones stop working",
                                      allowed: (row) => Boolean(row.link), run: newLinks }] : []),
        ] : []),
        ...(project.can_upload ? [{ text: "Delete", title: "Remove the ticked versions; this cannot be undone", danger: true,
                                    allowed: () => true, run: removeVersions }] : []),
      ],
    },
    // Copy link stays in view at the right, for every member; the rest for those who may change them.
    actions: project.can_upload || isPublic || shared?.can_upload ? (row) => {
      const copy = isPublic && row.link ? [copyLinkButton(row)] : [];
      if (!isPublic && !project.can_upload) return [publishButton(project, row)];
      if (!project.can_upload) return copy;
      const remove = element("button", "button small-button", "Remove");
      remove.type  = "button";
      remove.title = `Remove ${row.name} ${row.version}`;
      remove.addEventListener("click", async () => {
        const yes = await confirmAction(`Remove ${row.name} ${row.version}?`,
          isPublic ? "Its link stops working. This cannot be undone." : removeWords([row], false),
          "Remove", "Keep it");
        if (!yes) return;
        const result = await send("api/artifacts/delete", { org: organization, project: project.slug, name: row.name, version: row.version });
        if (result.ok) await refresh();
      });
      if (!isPublic) return shared?.can_upload ? [publishButton(project, row), remove] : [remove];
      // A new link for a version whose link went somewhere it should not have.
      const relink = element("button", "button small-button", "New link");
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
  page["link-text"].addEventListener("focus", () => page["link-text"].select());
  addEventListener("hashchange", drawProject);
  await refresh();
}

start().catch((error) => setText(page.count, `Artifacts could not be read: ${error.message}`));
