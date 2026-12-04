// The Environments page: what each project's runs have installed, built into container images,
// and the library they are built from: the organization's collections (how each install went,
// which projects tick it, and a Galaxy search to add more) and Python packages. Adding a
// collection only writes library.yml, through the code editor, which checks it and shows the
// change; installing is a separate, deliberate step.

// =============================================================================
// Imports
// =============================================================================

import { drawBackdrops }                                     from "./backdrop.js";
import { actionRow, rowButton }                              from "./actionrow.js";
import { element, setText, pageParts, sayProblem }                       from "./dom.js";
import { readExample }                                       from "./examples.js";
import { openEditor }                                        from "./editor.js";
import { drawNavbar }                                        from "./navbar.js";
import { chosenOrganization, inOrganization, readOrganizations } from "./orgs.js";
import { startPanels }                                       from "./panels.js";
import { fetchJson, send }                                   from "./session.js";
import { statusShape }                                       from "./shapes.js";
import { drawEnvironmentList, environmentPath, environmentYaml, newEnvironment, openEnvironmentForm, showEnvironment } from "./envtab.js";
import { drawPackageList, lookUp }                           from "./pythontab.js";
import { toYaml }                                            from "./yamlout.js";
import { plural, timeNode }                                  from "./format.js";
import { popup }                                             from "./popup.js";
import { dataTable }                                        from "./datatable.js";
import { confirmAction }                                     from "./confirm.js";
import { cloneMany }                                         from "./clone.js";
import { bulkOutcome, removeMany }                           from "./removal.js";
import { usedByLine }                                        from "./usedby.js";


// =============================================================================
// Constants
// =============================================================================

const page = pageParts(["count", "collections", "edit-library", "search-form", "search", "search-note", "results",
   "library-form", "heading", "library-tabs", "packages", "environments", "new-environment", "pypi-form", "pypi-name",
   "pypi-note", "pypi-result", "environment-detail", "environments-table", "all-environments"]);

const HEADINGS = { collections: "Find on Galaxy", python: "Find on PyPI", environments: "Environment" };

const POLL_MS = 3000;
const STATE_SHAPE = { installed: "ok", failed: "failed", installing: "running", "not installed": "skipped" };

let organization = "";
let library      = null;
let poller       = null;
// The environments, as api/environments gives them, once a tab that shows them is opened.
let environments = null;
// The table of every environment, shown in the main panel while none is opened, and the timer that
// keeps it current while one builds.
let environmentsTable = null;
let tablePoller       = null;
// Forms open in a pop-up over the page (new environment, an environment's settings or file, the
// library's file), so the table or the environment's state stays in view beneath.
let formBox   = null;
let formTitle = null;
// Closed by the page itself (a redraw after saving), not by the person: nothing to refresh.
let quietClose = false;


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

// Whether Galaxy signed the installed version, and whether that was checked, in a word.
function signatureOf(item) {
  if (item.status.signed === false) return "Unsigned";
  if (item.status.verified) return "Signature checked";
  if (item.status.signed) return "Signed";
  return "";
}

const SIGNATURE_SAYS = {
  "Unsigned": "Galaxy has no signature for this version, so nobody vouches that it is what its author published.",
  "Signature checked": "Galaxy's signature was checked against this server's keyring when it was installed.",
  "Signed": "Galaxy has a signature for this version; set galaxy_keyring in instance.yml to check it when installing.",
};

function stateText(item) {
  return item.status.state === "installed" ? `Installed ${item.version}`
    : item.status.state === "failed" ? `Install of ${item.version} failed`
    : item.status.state === "installing" ? `Installing ${item.version}…` : `${item.version}, not installed yet`;
}

function stateCell(item) {
  const cell = element("span", "run-status");
  cell.append(statusShape(STATE_SHAPE[item.status.state] ?? "skipped"), element("span", "small", stateText(item)));
  if (item.status.state === "failed" && item.status.message) {
    const details = element("details", "small");
    details.append(element("summary", "", "What ansible-galaxy said"), element("pre", "mono library-output", item.status.message));
    cell.append(details);
  }
  return cell;
}

// The environments that build a collection into their image, by hand (their collections:).
const environmentsWith = (item) => (environments?.environments ?? []).filter((environment) => environment.collections.includes(item.name));

function environmentLink(environment) {
  const link = element("a", "chip", environment.name);
  link.href  = `#environments/${encodeURIComponent(environment.slug)}`;
  link.title = `Open the ${environment.name} environment`;
  return link;
}

// Add to environment…: the environments that do not have it yet, each a button that writes it
// into that environment's collections, then shows the change to its file before saving.
function addToEnvironment(item) {
  const missing = environments.environments.filter((environment) => !environment.collections.includes(item.name));
  openBox(`Add ${item.name} to an environment`);
  const list = element("div", "form-actions");
  list.append(...missing.map((environment) => {
    const button = rowButton(environment.name, `Build ${item.name} into ${environment.name}'s image`);
    button.addEventListener("click", () => {
      const path = environment.file || environmentPath(organization, environment.slug);
      editEnvironmentFile(path, environmentYaml(environment, { collections: [...environment.collections, item.name] }), refresh);
    });
    return button;
  }));
  page["library-form"].replaceChildren(
    element("p", "small", `Choose the environment to build ${item.name} into. Its image then holds it for every run of the projects that use that environment, whether or not they tick it. A project that ticks it gets it in its runs anyway, in any environment.`),
    list);
}

function collectionActions(item) {
  if (!library.can_edit && !environments?.can_edit) return [];
  const found = [];
  if (environments?.can_edit && environmentsWith(item).length < environments.environments.length) {
    const add = rowButton("Add to environment…", `Build ${item.name} into an environment's image`);
    add.addEventListener("click", () => addToEnvironment(item));
    found.push(add);
  }
  if (!library.can_edit) return found;
  const install = rowButton(item.status.state === "installed" ? "Reinstall" : "Install",
                            `Install ${item.name} ${item.version} from Galaxy into the library`);
  install.disabled = item.status.state === "installing";
  install.addEventListener("click", () => startInstall(item.name, install));
  const remove = rowButton("Remove", inUseNow(item) ? `${item.name} is still used; shows by what`
                                                     : `Take ${item.name} out of the library`);
  remove.addEventListener("click", async () => {
    if (await refuseInUse([item])) return;
    openText({ [item.name]: null });
  });
  return [...found, install, remove];
}

const COLLECTION_COLUMNS = [
  { key: "name", label: "Collection", fixed: true, value: (item) => item.name, className: "mono" },
  { key: "namespace", label: "Namespace", shown: false, value: (item) => item.name.split(".")[0], className: "mono small" },
  { key: "state", label: "State", value: stateText, render: stateCell },
  { key: "signature", label: "Signature", value: signatureOf, render: (item) => {
    const said = signatureOf(item);
    if (!said) return "";
    const chip = element("span", `chip${said === "Unsigned" ? " warn-chip" : ""}`, said);
    chip.title = SIGNATURE_SAYS[said];
    return chip;
  } },
  { key: "projects", label: "Used by", value: (item) => item.projects.map((project) => project.name), render: (item) => {
    if (!item.projects.length) return element("span", "small muted", "No project ticks it yet");
    const used = element("div", "chips");
    used.append(...item.projects.map(projectLink));
    return used;
  } },
  { key: "environments", label: "In environments", value: (item) => environmentsWith(item).map((environment) => environment.name),
    sortValue: (item) => environmentsWith(item).length, render: (item) => {
      const found = environmentsWith(item);
      if (!found.length) return element("span", "small muted", "None");
      const chips = element("div", "chips");
      chips.append(...found.map(environmentLink));
      return chips;
    } },
  { key: "contents", label: "Brought with it", shown: false,
    value: (item) => Object.entries(item.status.contents ?? {}).filter(([name]) => name !== item.name).map(([name, version]) => `${name} ${version}`),
    className: "small muted" },
];

let collectionsTable = null;

// Names for a confirmation: up to twenty, then how many more.
function nameList(names) {
  const list = element("ul", "small removal-list");
  list.append(...names.slice(0, 20).map((name) => element("li", "mono", name)));
  if (names.length > 20) list.append(element("li", "muted", `and ${names.length - 20} more`));
  return list;
}

// Several things at once, one request each: how many went and why the rest did not.
async function eachOne(rows, ask) {
  const refused = [];
  let done = 0;
  for (const row of rows) {
    const result = await ask(row);
    if (result.ok) done += 1;
    else refused.push(`${row.name}: ${result.body.error ?? "refused"}`);
  }
  return { done, refused };
}

const inUseNow = (item) => item.projects.length > 0 || environmentsWith(item).length > 0;

// Collections a project ticks or an environment builds in stay in the library: say which use
// them, each linked, and take none out. True when it refused.
async function refuseInUse(rows) {
  const used = rows.filter(inUseNow);
  if (!used.length) return false;
  const detail = element("div", "used-by");
  detail.append(element("p", "small muted", "Nothing was removed. Untick them in their projects and take them out of their environments first (each opens its page):"),
    ...used.map((item) => usedByLine(item.name, [
      ...item.projects.map((project) => ({ label: project.name, kind: "project",
                                           href: `projects.html${inOrganization("", organization)}#${encodeURIComponent(project.slug)}` })),
      ...environmentsWith(item).map((environment) => ({ label: environment.name, kind: "environment",
                                                        href: `#environments/${encodeURIComponent(environment.slug)}` })),
    ])));
  await confirmAction(used.length === 1 ? `${used[0].name} is still used` : `${plural(used.length, "collection")} are still used`,
                      detail, null, "Close", false);
  return true;
}

async function installMany(rows, skipped) {
  const detail = element("div");
  detail.append(nameList(rows.map((item) => `${item.name} ${item.version}`)),
                element("p", "small muted", "Each is installed from Galaxy in the background; its State column shows how it goes."));
  if (!await confirmAction(`Install ${plural(rows.length, "collection")}?`, detail, `Install ${plural(rows.length, "collection")}`, "Cancel", false)) return false;
  const { done, refused } = await eachOne(rows, (item) => send("api/library/install", { org: organization, name: item.name }));
  await refresh();
  setText(page.count, bulkOutcome(`Started installing ${plural(done, "collection")}.`, "collection",
                                  [[skipped, "already installing, or not yours to install"], [refused.length, `refused (${refused.join("; ")})`]]));
  return true;
}

async function removeCollections(rows, skipped) {
  if (await refuseInUse(rows)) {
    setText(page.count, `Nothing was removed: ${plural(rows.filter(inUseNow).length, "collection")} still used.`);
    return false;
  }
  const names = rows.map((item) => item.name);
  // Each item changes library.yml to the library without it and the ones before it.
  const items = rows.map((item, index) => ({ name: item.name, wanted: [[library.file,
    () => libraryYaml(library.collections, Object.fromEntries(names.slice(0, index + 1).map((name) => [name, null])))]] }));
  const result = await removeMany(organization, { items, noun: "collection", nouns: "collections",
    note: "They are taken out of library.yml. " });
  if (!result.deleted && !result.refused) return false;
  await refresh();
  setText(page.count, bulkOutcome(result.deleted ? `Removed ${plural(result.deleted, "collection")} from the library.` : result.refused,
                                  "collection", [[skipped, "not yours to change"]]));
  return true;
}

function drawLibrary() {
  const busy = library.collections.some((item) => item.status.state === "installing");
  clearTimeout(poller);
  if (busy) poller = setTimeout(() => refresh().catch(() => {}), POLL_MS);
  if (address().tab !== "collections") return;
  const count = library.collections.length;
  setText(page.count, `${plural(count, "collection")}`);
  page["edit-library"].hidden = !library.can_edit;
  // The collections in the table engine.
  if (collectionsTable && page.collections.contains(page.collections.querySelector(".data-table, .empty"))) {
    collectionsTable.draw(library.collections);
    return;
  }
  collectionsTable = dataTable(page.collections, library.collections, {
    id: "collections", columns: COLLECTION_COLUMNS, search: "Find collections", noun: "collection", sort: "name",
    rowKey: (item) => item.name, actions: collectionActions,
    select: library.can_edit ? { actions: [
      { text: "Install", title: "Install the ticked collections from Galaxy into the library (Reinstall for those already there)",
        allowed: (item) => item.status.state !== "installing", run: installMany },
      { text: "Remove", title: "Take the ticked collections out of the library; refused, with what uses them, while a project ticks one or an environment builds it in", danger: true,
        run: removeCollections },
    ] } : undefined,
    filters: [
      { key: "state", label: "State", all: "Every state", options: () => [["installed", "Installed"], ["installing", "Installing"], ["failed", "Failed"], ["missing", "Not installed"]],
        match: (item, value) => (value === "missing" ? !["installed", "installing", "failed"].includes(item.status.state) : item.status.state === value) },
      { key: "signature", label: "Signature", all: "Any signature", options: () => [["Signature checked", "Checked"], ["Signed", "Signed"], ["Unsigned", "Unsigned"]],
        match: (item, value) => signatureOf(item) === value },
      { key: "namespace", label: "Namespace", options: (rows) => [...new Set(rows.map((item) => item.name.split(".")[0]))].sort().map((name) => [name, name]),
        match: (item, value) => item.name.startsWith(`${value}.`) },
    ],
    empty: "Nothing in the library yet. Find collections on Galaxy and add them.", howTo: "library/adding-a-collection", noMatch: "No collection matches.",
  });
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
  if (!reply.ok) sayProblem(page.count, reply.body, `The server said ${reply.status}.`);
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

function closeForm() {
  if (formBox?.isOpen()) {
    quietClose = true;
    formBox.close();
  }
  page["library-form"].hidden = true;
  page["library-form"].replaceChildren();
}

function openBox(title) {
  setText(formTitle, title);
  page["library-form"].hidden = false;
  formBox.open();
}

// Ask again while a build goes on; never while a form is open, which a redraw would close.
function pollEnvironments() {
  if (formBox?.isOpen()) tablePoller = setTimeout(pollEnvironments, POLL_MS);
  else refreshEnvironments().catch(() => {});
}

// Called when the person closes the pop-up by hand (×, Escape): the page is drawn again as it was.
async function closedByHand() {
  if (address().tab !== "collections") {
    await refreshEnvironments();
    return;
  }
  await refresh();
  if (page.results.children.length) page["search-form"].requestSubmit();
}

async function openText(changes) {
  const path = library.file;
  const response = await fetch(inOrganization(`api/config/file?path=${encodeURIComponent(path)}`, organization));
  const file = response.ok ? await response.json() : { text: "", base: "" };
  openBox(changes ? "Change the library" : "Edit library.yml");
  const close = async () => {
    closeForm();
    await refresh();
    if (page.results.children.length) page["search-form"].requestSubmit();
  };
  // Adding from Galaxy goes straight to the review of library.yml; editing it as text does not.
  openEditor(page["library-form"], organization, { ...file, path }, close,
             changes ? libraryYaml(library.collections, changes) : file.text ? null : await readExample("library").catch(() => null),
             null, { review: Boolean(changes), onBack: close });
}


// =============================================================================
// Tabs
// =============================================================================

// The address names the tab (and the environment shown): #environments/<name>, #collections,
// #python. Environments come first; the library tabs are what they are built from.
function address() {
  const [tab = "environments", slug = "", action = ""] = decodeURIComponent(location.hash.slice(1)).split("/");
  return { tab: ["collections", "python", "environments"].includes(tab) ? tab : "environments", slug, edit: action === "edit" };
}

// How an environment stands, as its mark and its word (the same words as the side list's detail).
function environmentState(environment) {
  if (!environments.podman) return { mark: "skipped", words: "Podman is not installed" };
  if (environment.status.state === "building") return { mark: "running", words: "Building…" };
  if (environment.ready) return { mark: "ok", words: "Ready" };
  if (environment.status.state === "failed" && environment.status.image === environment.image) return { mark: "failed", words: "Its build failed" };
  return { mark: null, words: environment.status.state === "built" ? "Changed since its build" : "Not built yet" };
}

const environmentWords = (environment) => environmentState(environment).words;

const ENVIRONMENT_COLUMNS = [
  { key: "name", label: "Name", fixed: true, value: (item) => item.name },
  { key: "state", label: "State", value: environmentWords, render: (item) => {
    const { mark, words } = environmentState(item);
    const cell = element("span", "run-status");
    cell.append(statusShape(mark), element("span", "small", words));
    return cell;
  } },
  { key: "ansible", label: "ansible-core", value: (item) => item.ansible, className: "small mono" },
  { key: "collections", label: "Collections", number: true, searched: false, value: (item) => item.collections.length },
  { key: "python", label: "Python packages", number: true, searched: false, value: (item) => Object.keys(item.python).length },
  { key: "system", label: "System packages", number: true, searched: false, value: (item) => item.system.length },
  { key: "projects", label: "Used by", value: (item) => item.projects.map((project) => project.name), sortValue: (item) => item.projects.length,
    render: (item) => {
      if (!item.projects.length) return element("span", "small muted", item.slug === "default" ? "Every project that names none" : "No project yet");
      const used = element("div", "chips");
      used.append(...item.projects.map(projectLink));
      return used;
    } },
  { key: "built", label: "Last build", searched: false, value: (item) => item.status.at ?? "",
    render: (item) => timeNode(item.status.at, { never: "Never built" }), className: "small" },
];

// Several environments at once, from the table's ticked rows. Builds start in the background,
// one request each; a test waits for its answer, as the single Test does.
const canBuild = () => Boolean(environments?.can_build && environments.podman);

function environmentOutcome(text, skipped, refused) {
  return bulkOutcome(text, "environment", [...skipped, [refused.length, `refused (${refused.join("; ")})`]]);
}

async function buildEnvironments(rows, skipped) {
  const detail = element("div");
  detail.append(nameList(rows.map((item) => item.name)), element("p", "small muted", "Each builds in the background; its State column shows how it goes."));
  if (!await confirmAction(`Build ${plural(rows.length, "environment")}?`, detail, `Build ${plural(rows.length, "environment")}`, "Cancel", false)) return false;
  const { done, refused } = await eachOne(rows, (item) => send("api/environments/build", { org: organization, env: item.slug }));
  await refreshEnvironments();
  setText(page.count, environmentOutcome(`Started building ${plural(done, "environment")}.`,
    [[skipped, "already building, or not yours to build"]], refused));
  return true;
}

async function testEnvironments(rows, skipped) {
  const detail = element("div");
  detail.append(nameList(rows.map((item) => item.name)), element("p", "small muted", "Each built image is run once: its Ansible, collections and pip's check for conflicts."));
  if (!await confirmAction(`Test ${plural(rows.length, "environment")}?`, detail, `Test ${plural(rows.length, "environment")}`, "Cancel", false)) return false;
  setText(page.count, `Testing ${plural(rows.length, "environment")}…`);
  const conflicted = [];
  const { done, refused } = await eachOne(rows, async (item) => {
    const reply = await send("api/environments/test", { org: organization, env: item.slug });
    const kept = new Set(item.keep_conflicts);
    if (reply.ok && !reply.body.error && reply.body.conflicts.some((conflict) => !kept.has(conflict.package))) conflicted.push(item.name);
    return reply.ok && reply.body.error ? { ok: false, body: reply.body } : reply;
  });
  await refreshEnvironments();
  const clean = done - conflicted.length;
  setText(page.count, environmentOutcome(`Tested ${plural(done, "environment")}: ${clean} clean${conflicted.length ? `, ${conflicted.length} with pip conflicts (${conflicted.join(", ")})` : ""}.`,
    [[skipped, "not built yet, or not yours to test"]], refused));
  return true;
}

async function cloneEnvironments(rows, skipped) {
  const result = await cloneMany(organization, { items: rows.map((item) => ({ name: item.name, file: item.file })),
                                                 noun: "environment", nouns: "environments" });
  if (!result.made.length && !result.refused) return false;
  await refreshEnvironments();
  setText(page.count, environmentOutcome(result.made.length ? `Copied ${plural(result.made.length, "environment")}.` : "",
    [[skipped, "built in, with no file of their own to copy, or not yours to copy"]], result.refused ? [result.refused] : []));
  // One copy made: open it, so it can be edited.
  if (result.made.length === 1) location.hash = `#environments/${encodeURIComponent(result.made[0].file.split("/").pop().replace(/\.ya?ml$/, ""))}`;
  return result.made.length > 0;
}

async function deleteEnvironments(rows, skipped) {
  const result = await removeMany(organization, { items: rows.map((item) => ({ name: item.name, file: item.file })),
    noun: "environment", nouns: "environments",
    note: rows.some((item) => item.slug === "default") ? "The built-in default takes the place of the Default. " : "" });
  if (!result.deleted && !result.refused) return false;
  await refreshEnvironments();
  setText(page.count, bulkOutcome(result.deleted ? `Deleted ${plural(result.deleted, "environment")}.` : result.refused, "environment",
    [[skipped, "built in, or not yours to delete"]]));
  return result.deleted > 0;
}

// Every environment in the table engine, opening one as its row in the side list does.
function drawEnvironmentTable() {
  const rows = environments?.environments ?? null;
  if (!environmentsTable) {
    environmentsTable = dataTable(page["environments-table"], rows, {
      id: "environments", columns: ENVIRONMENT_COLUMNS, sort: "name", noun: "environment", search: "Find environments",
      rowKey: (item) => item.slug, pick: (item) => { location.hash = `#environments/${encodeURIComponent(item.slug)}`; },
      select: { actions: [
        { text: "Build", title: "Build the ticked environments' images, in the background", allowed: (item) => canBuild() && item.status.state !== "building", run: buildEnvironments },
        { text: "Test", title: "Run each ticked environment's built image and check it", allowed: (item) => canBuild() && item.ready, run: testEnvironments },
        { text: "Clone", title: "Copy the ticked environments under new names", allowed: (item) => Boolean(environments?.can_edit && item.file), run: cloneEnvironments },
        { text: "Delete", title: "Delete the ticked environments' files; one a project names stops it", danger: true,
          allowed: (item) => Boolean(environments?.can_edit && !item.builtin), run: deleteEnvironments },
      ] },
      filters: [{ key: "state", label: "State", all: "Every state", options: (found) => [...new Set(found.map(environmentWords))].sort().map((words) => [words, words]),
                  match: (item, value) => environmentWords(item) === value }],
      empty: "No environments yet. An environment is what a project's runs have installed: Ansible, collections and packages. Make one with New environment.",
      howTo: "library/environments", noMatch: "No environment matches these filters.",
    });
    return;
  }
  environmentsTable.draw(rows);
}

function environmentContext() {
  // ``detail`` is where what changes an environment is drawn: the pop-up's holder. The
  // environment's own read-only detail stays in the main panel.
  return { organization, view: environments, detail: page["library-form"], refresh: refreshEnvironments,
           poll: pollEnvironments, openBox, isOpen: () => Boolean(formBox?.isOpen()),
           edit: (path, draft) => editEnvironmentFile(path, draft) };
}

async function editEnvironmentFile(path, draft, after = null) {
  const response = await fetch(inOrganization(`api/config/file?path=${encodeURIComponent(path)}`, organization));
  const file = response.ok ? await response.json() : { text: "", base: "" };
  openBox(`Edit ${path.split("/").pop()}`);
  const close = async () => {
    closeForm();
    await refreshEnvironments();
    if (after) await after();
  };
  openEditor(page["library-form"], organization, { ...file, path }, close, draft, null,
             { review: draft !== null, onBack: close });
}

async function refreshEnvironments() {
  environments = await fetchJson(inOrganization("api/environments", organization));
  showTab();
}

function showTab() {
  const { tab, slug } = address();
  for (const link of page["library-tabs"].querySelectorAll("a")) link.setAttribute("aria-current", String(link.dataset.tab === tab));
  closeForm();
  for (const node of document.querySelectorAll("[data-view]")) node.hidden = node.dataset.view !== tab;
  setText(page.heading, HEADINGS[tab]);
  page["edit-library"].hidden = tab !== "collections" || !library?.can_edit;
  page["new-environment"].hidden = tab !== "environments" || !environments?.can_edit;
  if (tab === "collections") {
    drawLibrary();
    return;
  }
  if (tab === "environments" && !environments) drawEnvironmentTable();
  if (!environments) {
    refreshEnvironments().catch((error) => setText(page.count, `The environments could not be read: ${error.message}`));
    return;
  }
  if (tab === "python") {
    drawPackageList(page.packages, environments);
    setText(page.count, "Packages the environments install");
    return;
  }
  // No environment named in the address: the table of them all, in the main panel.
  const chosen = environments.environments.find((item) => item.slug === slug);
  setText(page.count, plural(environments.environments.length, "environment"));
  drawEnvironmentList(page.environments, environments, chosen?.slug);
  setText(page.heading, chosen ? chosen.name : "Environments");
  page["environment-detail"].hidden  = !chosen;
  page["environments-table"].hidden  = Boolean(chosen);
  page["all-environments"].hidden    = !chosen;
  clearTimeout(tablePoller);
  if (!chosen) {
    page["environment-detail"].replaceChildren();
    drawEnvironmentTable();
    if (environments.environments.some((item) => item.status.state === "building")) tablePoller = setTimeout(pollEnvironments, POLL_MS);
  }
  if (chosen) showEnvironment(page["environment-detail"], chosen, environmentContext());
  // #environments/<name>/edit (Launch's Edit link) opens its form; the address then drops
  // /edit, so going back or reloading shows the environment.
  if (chosen && address().edit) {
    history.replaceState(history.state, "", `${location.pathname}${location.search}#environments/${encodeURIComponent(chosen.slug)}`);
    if (environments.can_edit) openEnvironmentForm(page["library-form"], chosen, environmentContext());
  }
}


// =============================================================================
// Loading
// =============================================================================

async function refresh() {
  library = await fetchJson(inOrganization("api/library", organization));
  // The collections table says which environments build each one in, and offers to add it.
  environments = await fetchJson(inOrganization("api/environments", organization)).catch(() => environments);
  drawLibrary();
}

async function start() {
  drawNavbar("environments");
  startPanels("environments");
  drawBackdrops();
  organization = chosenOrganization((await readOrganizations()).organizations);
  // The pop-up the forms open in. Closed with its ×, Escape or a form's own Cancel; closing it
  // by hand drops a form half filled in, and the page is drawn again as it was.
  formTitle = element("h2", "", "");
  const holder = element("div", "popup-content");
  holder.append(formTitle, page["library-form"]);
  formBox = popup(holder, { label: "Environments", closed: () => {
    // Closed and opened again at once (an address that opens a form): that form is not to be dropped.
    if (formBox.isOpen()) {
      quietClose = false;
      return;
    }
    page["library-form"].replaceChildren();
    if (!quietClose) closedByHand().catch(() => {});
    quietClose = false;
  } });
  page["search-form"].addEventListener("submit", (event) => search(event).catch((error) => setText(page["search-note"], `Galaxy could not be searched: ${error.message}`)));
  page["edit-library"].addEventListener("click", () => openText(null));
  page["new-environment"].addEventListener("click", () => newEnvironment(page["library-form"], environmentContext()));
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
  start().catch((error) => setText(page.count, `Environments could not be read: ${error.message}`));
}
