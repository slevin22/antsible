// The Library page: the organization's collections, how each install went and which projects
// tick it, and a Galaxy search to add more. Adding only writes library.yml, through the code
// editor, which checks it and shows the change; installing is a separate, deliberate step.

// =============================================================================
// Imports
// =============================================================================

import { drawBackdrops }                                     from "./backdrop.js";
import { element, setText }                                  from "./dom.js";
import { EXAMPLES }                                          from "./examples.js";
import { openEditor }                                        from "./editor.js";
import { drawNavbar }                                        from "./navbar.js";
import { chosenOrganization, inOrganization, readOrganizations } from "./orgs.js";
import { startPanels }                                       from "./panels.js";
import { goToLogin, send }                                   from "./session.js";
import { statusShape }                                       from "./shapes.js";
import { toYaml }                                            from "./yamlout.js";


// =============================================================================
// Constants
// =============================================================================

const page = Object.fromEntries(
  ["count", "collections", "edit-library", "search-form", "search", "search-note", "results",
   "library-form", "heading"].map((id) => [id, document.getElementById(id)]));

const POLL_MS = 3000;
const STATE_SHAPE = { installed: "ok", failed: "failed", installing: "running", "not installed": "skipped" };

let organization = "";
let library      = null;
let poller       = null;


// =============================================================================
// Helpers
// =============================================================================

async function fetchJson(path) {
  const response = await fetch(path);
  if (response.status === 401) goToLogin(`library.html${location.search}`);
  if (!response.ok) throw new Error(String(response.status));
  return response.json();
}

// The library as the text of its file, with ``changes`` (name → version, or null to drop).
export function libraryYaml(collections, changes = {}) {
  const versions = Object.fromEntries(collections.map((item) => [item.name, item.version]));
  for (const [name, version] of Object.entries(changes)) {
    if (version === null) delete versions[name];
    else versions[name] = version;
  }
  const sorted = Object.keys(versions).sort();
  return `${toYaml({ collections: Object.fromEntries(sorted.map((name) => [name, { version: versions[name] }])) })}\n`;
}

function projectLink(project) {
  const link = element("a", "chip", project.name);
  link.href  = `projects.html${inOrganization("", organization)}#${encodeURIComponent(project.slug)}`;
  return link;
}


// =============================================================================
// Drawing
// =============================================================================

function collectionRow(item) {
  const row  = element("div", "library-row");
  const text = element("div", "home-run-text");
  const head = element("span", "home-run-name mono", item.name);
  const said = item.status.state === "installed" ? `Installed ${item.version}`
    : item.status.state === "failed" ? `Install of ${item.version} failed`
    : item.status.state === "installing" ? `Installing ${item.version}…` : `${item.version}, not installed yet`;
  text.append(head, element("span", "small muted", said));
  if (item.projects.length) {
    const used = element("div", "chips");
    used.append(...item.projects.map(projectLink));
    text.append(used);
  } else text.append(element("span", "small muted", "No project ticks it yet."));
  if (item.status.state === "failed" && item.status.message) {
    const details = element("details", "small");
    details.append(element("summary", "", "What ansible-galaxy said"), element("pre", "mono library-output", item.status.message));
    text.append(details);
  }
  const actions = element("div", "library-actions");
  if (library.can_edit) {
    const install = element("button", "button", item.status.state === "installed" ? "Reinstall" : "Install");
    install.type = "button";
    install.disabled = item.status.state === "installing";
    install.addEventListener("click", () => startInstall(item.name, install));
    const remove = element("button", "button", "Remove");
    remove.type = "button";
    remove.disabled = item.projects.length > 0;
    remove.title = item.projects.length ? "Untick it in its projects first" : "";
    remove.addEventListener("click", () => openText({ [item.name]: null }));
    actions.append(install, remove);
  }
  row.append(statusShape(STATE_SHAPE[item.status.state] ?? "skipped"), text, actions);
  return row;
}

function drawLibrary() {
  const count = library.collections.length;
  setText(page.count, `${count} collection${count === 1 ? "" : "s"}`);
  page["edit-library"].hidden = !library.can_edit;
  page.collections.replaceChildren(...(count ? library.collections.map(collectionRow)
    : [element("p", "empty", "Nothing in the library yet. Find collections on Galaxy and add them.")]));
  const busy = library.collections.some((item) => item.status.state === "installing");
  clearTimeout(poller);
  if (busy) poller = setTimeout(() => refresh().catch(() => {}), POLL_MS);
}

function resultRow(result) {
  const row  = element("div", "library-row");
  const text = element("div", "home-run-text");
  const name = element("a", "home-run-name mono", result.name);
  const [namespace, collection] = result.name.split(".");
  name.href = `https://galaxy.ansible.com/ui/repo/published/${encodeURIComponent(namespace)}/${encodeURIComponent(collection)}/`;
  name.target = "_blank";
  name.rel = "noopener noreferrer";
  text.append(name, element("span", "small muted", `${result.version}${result.signed ? " · signed" : ""}${result.requires ? ` · Ansible ${result.requires}` : ""}`));
  if (result.description) text.append(element("span", "small", result.description));
  if (result.dependencies.length) text.append(element("span", "small muted", `Needs ${result.dependencies.join(", ")}`));
  const held = library.collections.find((item) => item.name === result.name);
  const actions = element("div", "library-actions");
  if (library.can_edit) {
    const add = element("button", held ? "button" : "button-primary",
                        held ? (held.version === result.version ? "In the library" : `Update to ${result.version}`) : "Add");
    add.type = "button";
    add.disabled = held?.version === result.version;
    add.addEventListener("click", () => openText({ [result.name]: result.version }));
    actions.append(add);
  }
  row.append(text, actions);
  return row;
}


// =============================================================================
// Actions
// =============================================================================

async function startInstall(name, button) {
  button.disabled = true;
  const reply = await send("api/library/install", { org: organization, name });
  if (!reply.ok) setText(page.count, reply.body.error ?? `The server said ${reply.status}.`);
  await refresh();
}

async function search(event) {
  event.preventDefault();
  const query = page.search.value.trim();
  if (!query) return;
  setText(page["search-note"], "Asking Galaxy…");
  page.results.replaceChildren();
  const found = await fetchJson(inOrganization(`api/library/search?q=${encodeURIComponent(query)}`, organization));
  if (found.error) {
    setText(page["search-note"], found.error);
    return;
  }
  setText(page["search-note"], found.results.length ? `${found.results.length} found, newest versions` : "Nothing found.");
  page.results.replaceChildren(...found.results.map(resultRow));
}

async function openText(changes) {
  const path = library.file;
  const response = await fetch(inOrganization(`api/config/file?path=${encodeURIComponent(path)}`, organization));
  const file = response.ok ? await response.json() : { text: "", base: "" };
  const shown = ["results", "search-form", "search-note"];
  for (const id of shown) page[id].hidden = true;
  setText(page.heading, changes ? "Change the library" : "Edit library.yml");
  page["library-form"].hidden = false;
  openEditor(page["library-form"], organization, { ...file, path }, async () => {
    page["library-form"].hidden = true;
    for (const id of shown) page[id].hidden = false;
    setText(page.heading, "Find on Galaxy");
    await refresh();
    if (page.results.children.length) page["search-form"].requestSubmit();
  }, changes ? libraryYaml(library.collections, changes) : file.text ? null : EXAMPLES.library());
}


// =============================================================================
// Loading
// =============================================================================

async function refresh() {
  library = await fetchJson(inOrganization("api/library", organization));
  drawLibrary();
}

async function start() {
  drawNavbar("library");
  startPanels("library");
  drawBackdrops();
  organization = chosenOrganization((await readOrganizations()).organizations);
  page["search-form"].addEventListener("submit", (event) => search(event).catch((error) => setText(page["search-note"], `Galaxy could not be searched: ${error.message}`)));
  page["edit-library"].addEventListener("click", () => openText(null));
  await refresh();
}

if (typeof document !== "undefined" && page.count) {
  start().catch((error) => setText(page.count, `The library could not be read: ${error.message}`));
}
