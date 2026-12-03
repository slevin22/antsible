// The Library page: the organization's collections, how each install went and which projects
// tick it, and a Galaxy search to add more. Adding only writes library.yml, through the code
// editor, which checks it and shows the change; installing is a separate, deliberate step.

// =============================================================================
// Imports
// =============================================================================

import { drawBackdrops }                                     from "./backdrop.js";
import { actionRow, rowButton }                              from "./actionrow.js";
import { element, setText, pageParts }                       from "./dom.js";
import { EXAMPLES }                                          from "./examples.js";
import { openEditor }                                        from "./editor.js";
import { drawNavbar }                                        from "./navbar.js";
import { chosenOrganization, inOrganization, readOrganizations } from "./orgs.js";
import { startPanels }                                       from "./panels.js";
import { fetchJson, send }                                   from "./session.js";
import { statusShape }                                       from "./shapes.js";
import { drawEnvironmentList, newEnvironment, showEnvironment } from "./envtab.js";
import { drawPackageList, lookUp }                           from "./pythontab.js";
import { drawTree, treeOf }                                  from "./tree.js";
import { toYaml }                                            from "./yamlout.js";
import { plural }                                            from "./format.js";


// =============================================================================
// Constants
// =============================================================================

const page = pageParts(["count", "collections", "edit-library", "search-form", "search", "search-note", "results",
   "library-form", "heading", "library-tabs", "packages", "environments", "new-environment", "pypi-form", "pypi-name",
   "pypi-note", "pypi-result", "environment-detail"]);

const HEADINGS = { collections: "Find on Galaxy", python: "Find on PyPI", environments: "Environment" };

const POLL_MS = 3000;
const STATE_SHAPE = { installed: "ok", failed: "failed", installing: "running", "not installed": "skipped" };

let organization = "";
let library      = null;
let poller       = null;
// The environments, as api/environments gives them, once a tab that shows them is opened.
let environments = null;


// =============================================================================
// Helpers
// =============================================================================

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
  const said = item.status.state === "installed" ? `Installed ${item.version}`
    : item.status.state === "failed" ? `Install of ${item.version} failed`
    : item.status.state === "installing" ? `Installing ${item.version}…` : `${item.version}, not installed yet`;
  const body = [element("span", "home-run-name mono", item.name), element("span", "small muted", said)];
  // Whether Galaxy signed this version, whether that was checked, and the exact set it put in place.
  const marks = element("div", "chips");
  if (item.status.signed === false) {
    const chip = element("span", "chip warn-chip", "Unsigned");
    chip.title = "Galaxy has no signature for this version, so nobody vouches that it is what its author published.";
    marks.append(chip);
  } else if (item.status.verified) {
    const chip = element("span", "chip", "Signature checked");
    chip.title = "Galaxy's signature was checked against this server's keyring when it was installed.";
    marks.append(chip);
  } else if (item.status.signed) {
    const chip = element("span", "chip", "Signed");
    chip.title = "Galaxy has a signature for this version; set galaxy_keyring in instance.yml to check it when installing.";
    marks.append(chip);
  }
  if (marks.childElementCount) body.push(marks);
  const others = Object.entries(item.status.contents ?? {}).filter(([name]) => name !== item.name);
  if (others.length) {
    const pulled = element("span", "small muted", `With ${others.map(([name, version]) => `${name} ${version}`).join(", ")}`);
    pulled.title = "What it needed, at these exact versions; installing it again installs exactly these.";
    body.push(pulled);
  }
  if (item.projects.length) {
    const used = element("div", "chips");
    used.append(...item.projects.map(projectLink));
    body.push(used);
  } else body.push(element("span", "small muted", "No project ticks it yet."));
  if (item.status.state === "failed" && item.status.message) {
    const details = element("details", "small");
    details.append(element("summary", "", "What ansible-galaxy said"), element("pre", "mono library-output", item.status.message));
    body.push(details);
  }
  const actions = [];
  if (library.can_edit) {
    const install = rowButton(item.status.state === "installed" ? "Reinstall" : "Install",
                              `Install ${item.name} ${item.version} from Galaxy into the library`);
    install.disabled = item.status.state === "installing";
    install.addEventListener("click", () => startInstall(item.name, install));
    const remove = rowButton("Remove", item.projects.length ? "Untick it in its projects first" : `Take ${item.name} out of the library`);
    remove.disabled = item.projects.length > 0;
    remove.addEventListener("click", () => openText({ [item.name]: null }));
    actions.push(install, remove);
  }
  return actionRow({ mark: statusShape(STATE_SHAPE[item.status.state] ?? "skipped"), body, actions, label: item.name });
}

function drawLibrary() {
  const busy = library.collections.some((item) => item.status.state === "installing");
  clearTimeout(poller);
  if (busy) poller = setTimeout(() => refresh().catch(() => {}), POLL_MS);
  if (address().tab !== "collections") return;
  const count = library.collections.length;
  setText(page.count, `${plural(count, "collection")}`);
  page["edit-library"].hidden = !library.can_edit;
  // Collections by namespace, as folders that fold.
  page.collections.replaceChildren(...(count
    ? drawTree(treeOf(library.collections, (item) => [item.name.split(".")[0]]), collectionRow, { storage: "antsible-library-closed" })
    : [element("p", "empty", "Nothing in the library yet. Find collections on Galaxy and add them.")]));
}

function resultRow(result) {
  const name = element("a", "home-run-name mono", result.name);
  const [namespace, collection] = result.name.split(".");
  name.href = `https://galaxy.ansible.com/ui/repo/published/${encodeURIComponent(namespace)}/${encodeURIComponent(collection)}/`;
  name.target = "_blank";
  name.rel = "noopener noreferrer";
  name.title = `Open ${result.name} on Galaxy`;
  const body = [name, element("span", "small muted", `${result.version}${result.signed ? " · signed" : ""}${result.requires ? ` · Ansible ${result.requires}` : ""}`)];
  if (result.description) body.push(element("span", "small", result.description));
  if (result.dependencies.length) body.push(element("span", "small muted", `Needs ${result.dependencies.join(", ")}`));
  const held = library.collections.find((item) => item.name === result.name);
  const actions = [];
  if (library.can_edit) {
    const add = rowButton(held ? (held.version === result.version ? "In the library" : `Update to ${result.version}`) : "Add",
                          held ? "" : `Add ${result.name} ${result.version} to the library`, held ? "button" : "button-primary");
    add.disabled = held?.version === result.version;
    add.addEventListener("click", () => openText({ [result.name]: result.version }));
    actions.push(add);
  }
  return actionRow({ body, actions, label: result.name });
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
// Tabs
// =============================================================================

// The address names the tab (and the environment shown): #collections, #python,
// #environments/<name>.
function address() {
  const [tab = "collections", slug = ""] = decodeURIComponent(location.hash.slice(1)).split("/");
  return { tab: ["collections", "python", "environments"].includes(tab) ? tab : "collections", slug };
}

function environmentContext() {
  return { organization, view: environments, detail: page["environment-detail"], refresh: refreshEnvironments,
           edit: (path, draft) => editEnvironmentFile(path, draft) };
}

async function editEnvironmentFile(path, draft) {
  const response = await fetch(inOrganization(`api/config/file?path=${encodeURIComponent(path)}`, organization));
  const file = response.ok ? await response.json() : { text: "", base: "" };
  for (const node of document.querySelectorAll("#galaxy-panel [data-view]")) node.hidden = true;
  page["library-form"].hidden = false;
  openEditor(page["library-form"], organization, { ...file, path }, async () => {
    page["library-form"].hidden = true;
    await refreshEnvironments();
  }, draft);
}

async function refreshEnvironments() {
  environments = await fetchJson(inOrganization("api/environments", organization));
  showTab();
}

function showTab() {
  const { tab, slug } = address();
  for (const link of page["library-tabs"].querySelectorAll("a")) link.setAttribute("aria-current", String(link.dataset.tab === tab));
  page["library-form"].hidden = true;
  for (const node of document.querySelectorAll("[data-view]")) node.hidden = node.dataset.view !== tab;
  setText(page.heading, HEADINGS[tab]);
  page["edit-library"].hidden = tab !== "collections" || !library?.can_edit;
  page["new-environment"].hidden = tab !== "environments" || !environments?.can_edit;
  if (tab === "collections") {
    drawLibrary();
    return;
  }
  if (!environments) {
    refreshEnvironments().catch((error) => setText(page.count, `The environments could not be read: ${error.message}`));
    return;
  }
  if (tab === "python") {
    drawPackageList(page.packages, environments);
    setText(page.count, "Packages the environments install");
    return;
  }
  const chosen = environments.environments.find((item) => item.slug === slug) ?? environments.environments[0];
  setText(page.count, plural(environments.environments.length, "environment"));
  drawEnvironmentList(page.environments, environments, chosen?.slug);
  setText(page.heading, chosen ? chosen.name : "Environments");
  if (chosen) showEnvironment(page["environment-detail"], chosen, environmentContext());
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
  page["new-environment"].addEventListener("click", () => {
    setText(page.heading, "New environment");
    newEnvironment(page["environment-detail"], environmentContext());
  });
  page["pypi-form"].addEventListener("submit", (event) => {
    event.preventDefault();
    const name = page["pypi-name"].value.trim();
    if (name) lookUp(name, page["pypi-result"], page["pypi-note"], environmentContext()).catch((error) => setText(page["pypi-note"], error.message));
  });
  addEventListener("hashchange", showTab);
  await refresh();
  showTab();
}

if (typeof document !== "undefined" && page.count) {
  start().catch((error) => setText(page.count, `The library could not be read: ${error.message}`));
}
