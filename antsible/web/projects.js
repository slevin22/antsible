// The Projects page: an organization's projects, how each one's files were last synced, the
// playbooks in it, and syncing it for those who may.

// =============================================================================
// Imports
// =============================================================================

import { drawBackdrops }                                     from "./backdrop.js";
import { element, setText, pageParts, addFact, sayProblem, emptyState }              from "./dom.js";
import { listRow, markCurrent }                              from "./listrow.js";
import { ago }                                               from "./homeview.js";
import { drawNavbar }                                        from "./navbar.js";
import { chosenOrganization, inOrganization, readOrganizations, readWritable } from "./orgs.js";
import { openLayout }                                        from "./layoutpanel.js";
import { reviewRemoval }                                     from "./removal.js";
import { fetchJson, send }                                   from "./session.js";
import { statusShape, workflowShape }                        from "./shapes.js";
import { startPanels }                                       from "./panels.js";
import { openProjectForm }                                   from "./projectform.js";
import { colourLines }                                       from "./editor.js";
import { plural }                                            from "./format.js";


// =============================================================================
// Constants
// =============================================================================

const SYNC_POLL_MS = 1500;

const page = pageParts(["count", "projects", "project-name", "project-owner", "project-about", "project-facts", "sync",
   "playbooks-section", "playbooks", "new-project", "edit-project", "delete-project", "layout-project", "project-form", "children-section",
   "children", "playbook-view"]);

// The parts of the detail panel the form takes the place of while it is open.
const DETAIL = ["project-about", "project-facts", "sync", "children-section", "playbooks-section"];

let shownProject = null;

// How each sync state is marked and said.
const STATES = {
  "never"   : [null,      "Not synced yet"],
  "syncing" : ["running", "Syncing…"],
  "synced"  : ["ok",      "Synced"],
  "failed"  : ["failed",  "Sync failed"],
  "in place": ["ok",      "Read in place"],
  "missing" : ["failed",  "Folder not found"],
};

let organization = "";
let projects     = [];


// =============================================================================
// Helpers
// =============================================================================

// The address names a project, and optionally one of its playbooks: #project/repository/path.
function chosenParts() {
  const [slug = "", repository, path] = location.hash.slice(1).split("/").map(decodeURIComponent);
  return { slug, playbook: repository && path ? { repository, path } : null };
}

function chosenSlug() {
  return chosenParts().slug;
}

function playbookAddress(slug, book) {
  return `#${encodeURIComponent(slug)}/${encodeURIComponent(book.repository)}/${encodeURIComponent(book.path)}`;
}

// Which state speaks for a whole project: the most urgent of its repositories'.
const URGENCY = ["missing", "failed", "syncing", "never", "synced", "in place"];

function stateOf(status) {
  const [shape, words] = STATES[status.state] ?? [null, status.state];
  const when = status.at ? ` ${ago(Date.now() / 1000 - Date.parse(status.at) / 1000)}` : "";
  return { status: shape, words: `${words}${when}` };
}

function projectState(project) {
  const states = project.repositories.map((repository) => repository.status);
  return stateOf(states.sort((a, b) => URGENCY.indexOf(a.state) - URGENCY.indexOf(b.state))[0]);
}

const fact = addFact;


// =============================================================================
// Drawing
// =============================================================================

function projectRow(project) {
  const { status, words } = projectState(project);
  const count = project.repositories.length;
  return listRow({ href: `#${encodeURIComponent(project.slug)}`, data: { slug: project.slug }, name: project.name,
                   detail: count > 1 ? `${count} repositories · ${words}` : words, mark: statusShape(status),
                   title: project.description || project.name });
}

function playbookRow(book, named) {
  return listRow({ href: playbookAddress(shownProject.slug, book), title: "Open this playbook", mono: true,
                   name: named ? `${book.repository} / ${book.path}` : book.path, mark: statusShape("ok"),
                   detail: book.plays.filter(Boolean).join(" · ") || "Unnamed play",
                   end: `${plural(book.plays.length, "play")}` });
}

// One repository: where it comes from, how its files were last synced, and git's reason when a
// sync failed.
function repositoryNode(repository, named) {
  const node  = element("section", "repository");
  const facts = element("dl", "facts");
  if (named) node.append(element("h3", "section-title", repository.name));
  if (repository.kind === "git") {
    fact(facts, "Repository", repository.address);
    fact(facts, "Branch", repository.branch ?? "the default branch");
  } else {
    fact(facts, "Folder on the server", repository.path);
  }
  fact(facts, "Files", stateOf(repository.status).words);
  if (repository.status.commit) {
    fact(facts, "Commit", `${repository.status.commit.slice(0, 10)} · ${repository.status.subject}`);
  }
  node.append(facts);
  if (repository.status.state === "failed") node.append(element("pre", "sync-output", repository.status.message));
  if (repository.status.state === "missing") node.append(element("p", "small failed", repository.status.message));
  return node;
}

// A project's templates and workflows, each linking to it on Launch.
function childRow(item, workflow) {
  return listRow({ href: `launch.html${inOrganization("", organization)}#${workflow ? "w:" : ""}${encodeURIComponent(shownProject.slug)}/${encodeURIComponent(item.slug)}`,
                   name: item.name, detail: [workflow ? "Workflow" : "Template", ...item.group].join(" · "),
                   mark: workflow ? workflowShape() : statusShape("ok"), title: `Open ${item.name} on Launch` });
}

function closeForm() {
  page["project-form"].hidden = true;
  page["project-form"].replaceChildren();
  for (const id of DETAIL) page[id].classList.remove("away");
}

// The repository's layout, in the form's place.
function openLayoutPanel(project) {
  for (const id of DETAIL) page[id].classList.add("away");
  page["edit-project"].hidden = page["delete-project"].hidden = page["layout-project"].hidden = true;
  page["project-form"].hidden = false;
  openLayout(page["project-form"], organization, project, async (saved) => {
    closeForm();
    if (saved) await refresh();
    else drawDetail(project);
  });
}

// Deleting a project removes its folder: its file, templates, workflows and schedules.
function openRemoval(project) {
  for (const id of DETAIL) page[id].classList.add("away");
  page["edit-project"].hidden = page["delete-project"].hidden = page["layout-project"].hidden = true;
  page["project-form"].hidden = false;
  reviewRemoval(page["project-form"], organization, {
    what: `the project ${project.name}`, file: project.file,
    note: "That is the project with its templates, workflows and schedules; its repository is not touched. ",
    back: () => drawDetail(project),
    done: async () => {
      closeForm();
      history.replaceState(history.state, "", location.pathname + location.search);
      await refresh();
    },
  });
}

async function openForm(project) {
  for (const id of DETAIL) page[id].classList.add("away");
  page["edit-project"].hidden = page["delete-project"].hidden = page["layout-project"].hidden = true;
  page["project-form"].hidden = false;
  if (!project) {
    setText(page["project-name"], "New project");
    setText(page["project-owner"], "");
  }
  const [library, environments] = await Promise.all([
    fetch(inOrganization("api/library", organization))
      .then((response) => (response.ok ? response.json() : { collections: [] })).catch(() => ({ collections: [] })),
    fetch(inOrganization("api/environments", organization))
      .then((response) => (response.ok ? response.json() : { environments: [] })).catch(() => ({ environments: [] }))]);
  openProjectForm(page["project-form"], organization, project, async (saved, slug) => {
    closeForm();
    if (saved && !project && slug) history.replaceState(history.state, "", `#${encodeURIComponent(slug)}`);
    await refresh();
  }, library.collections.map((item) => item.name), environments.environments.map((item) => ({ slug: item.slug, name: item.name })));
}

function drawDetail(project) {
  shownProject = project;
  closeForm();
  page["edit-project"].hidden = page["delete-project"].hidden = !project.can_edit;
  page["layout-project"].hidden = false;
  const children = [...(project.templates ?? []).map((item) => childRow(item, false)),
                    ...(project.workflows ?? []).map((item) => childRow(item, true))];
  page["children-section"].hidden = false;
  page.children.replaceChildren(...(children.length ? children
    : [emptyState("No templates or workflows yet. Open a playbook below and choose Make a template.", "templates/making-one")]));
  const named = project.repositories.length > 1;
  setText(page["project-name"], project.name);
  setText(page["project-owner"], project.owner ? `owned by ${project.owner}` : "");
  setText(page["project-about"], project.description);
  page["project-facts"].replaceChildren(...project.repositories.map((repository) => repositoryNode(repository, named)));
  if (project.collections?.length) {
    const used = element("div", "chips");
    used.append(...project.collections.map((name) => {
      const link = element("a", "chip mono", name);
      link.href  = `environments.html${inOrganization("", organization)}#collections`;
      return link;
    }));
    const block = element("div", "project-collections");
    block.append(element("span", "small muted", "Collections from the library"), used);
    page["project-facts"].append(block);
  }
  page.sync.hidden   = !project.can_sync;
  page.sync.disabled = project.repositories.some((repository) => repository.status.state === "syncing");

  const books   = project.playbooks ?? [];
  const waiting = project.repositories.some((repository) => repository.kind === "git" && repository.status.state !== "synced");
  page["playbooks-section"].hidden = false;
  page.playbooks.replaceChildren(...(books.length ? books.map((book) => playbookRow(book, named))
    : [element("p", "empty", waiting ? "Playbooks appear once the project has synced."
                                     : "No playbooks found at the top or in playbooks/.")]));
}

// One playbook in place of the project's details: its plays, the templates that run it, and
// its text, coloured, with line numbers.
async function showPlaybook(slug, book) {
  const found = await fetchJson(inOrganization(`api/playbook?project=${encodeURIComponent(slug)}`
    + `&repository=${encodeURIComponent(book.repository)}&path=${encodeURIComponent(book.path)}`, organization));
  for (const id of DETAIL) page[id].classList.add("away");
  page["edit-project"].hidden = page["delete-project"].hidden = page["layout-project"].hidden = true;
  const view = page["playbook-view"];
  view.hidden = false;
  const back = element("a", "", `← ${shownProject?.name ?? slug}`);
  back.href  = `#${encodeURIComponent(slug)}`;
  const facts = element("dl", "facts");
  const add = (term, value) => addFact(facts, term, value);
  if (found.named) add("Repository", found.repository);
  add("Plays", found.plays.filter(Boolean).join(" · ") || "Unnamed play");
  const users = element("span", "link-list");
  for (const template of found.templates) {
    const link = element("a", "", template.name);
    link.href  = `launch.html${inOrganization("", organization)}#${encodeURIComponent(slug)}/${encodeURIComponent(template.slug)}`;
    users.append(link);
  }
  add("Run by", found.templates.length ? users : "No template runs it yet");
  // A template that runs this playbook, its form filled in on the Launch page.
  const actions = element("div", "form-actions");
  if (shownProject?.can_edit) {
    const make = element("a", "button", "Make a template");
    make.href  = inOrganization(`launch.html?${new URLSearchParams({
      make: "template", project: slug, repository: found.named ? book.repository : "", playbook: book.path,
      play: found.plays.find(Boolean) ?? "" })}`, organization);
    make.title = `Make a template that runs ${book.path}`;
    actions.append(make);
  }
  const code = element("div", "code");
  const lines = found.text.split("\n");
  if (lines.at(-1) === "") lines.pop();
  code.append(...lines.map((text, index) => {
    const row = element("div", "code-line");
    const body = element("span", "code-text");
    body.append(...colourLines(text));
    row.append(element("span", "code-number", String(index + 1)), body);
    return row;
  }));
  if (found.cut) code.append(element("p", "small muted", "The playbook is longer than shown here."));
  view.replaceChildren(back, element("h3", "mono", found.path), facts, actions, code);
}

async function showChosen() {
  const slug = chosenSlug();
  page["playbook-view"].hidden = true;
  markCurrent(page.projects, "slug", slug);
  if (!projects.some((project) => project.slug === slug)) {
    setText(page["project-name"], projects.length ? "Choose a project" : "No projects yet");
    closeForm();
    for (const id of ["edit-project", "delete-project", "layout-project", "sync"]) page[id].hidden = true;
    return;
  }
  const project = await fetchJson(inOrganization(`api/project?slug=${encodeURIComponent(slug)}`, organization));
  drawDetail(project);
  const { playbook } = chosenParts();
  if (playbook) await showPlaybook(slug, playbook);
  if (project.repositories.some((repository) => repository.status.state === "syncing")) {
    setTimeout(refresh, SYNC_POLL_MS);
  }
}


// =============================================================================
// Loading
// =============================================================================

async function refresh() {
  projects = await fetchJson(inOrganization("api/projects", organization));
  setText(page.count, `${plural(projects.length, "project")}`);
  page.projects.replaceChildren(...(projects.length ? projects.map(projectRow)
    : [emptyState("No projects yet. A project says where playbooks come from: a Git repository or a folder on the server. Make one with New project.", "projects")]));
  if (!location.hash && projects.length) {
    history.replaceState(history.state, "", `#${encodeURIComponent(projects[0].slug)}`);
  }
  await showChosen();
}

async function sync() {
  page.sync.disabled = true;
  const result = await send("api/projects/sync", { org: organization, project: chosenSlug() });
  if (!result.ok) sayProblem(page["project-about"], result.body, `The server said ${result.status}.`);
  await refresh();
}

async function start() {
  drawNavbar("projects");
  startPanels("projects");
  drawBackdrops();
  const { organizations } = await readOrganizations();
  organization = chosenOrganization(organizations);
  page.sync.addEventListener("click", sync);
  page["new-project"].addEventListener("click", () => openForm(null));
  // Only for those who may save one: others would fill in the form and be refused.
  readWritable(organization).then((writable) => { page["new-project"].hidden = !writable.organization; });
  page["edit-project"].addEventListener("click", () => openForm(shownProject));
  page["delete-project"].addEventListener("click", () => openRemoval(shownProject));
  page["layout-project"].addEventListener("click", () => openLayoutPanel(shownProject));
  addEventListener("hashchange", () => showChosen().catch(() => {}));
  await refresh();
}

start().catch((error) => setText(page.count, `Projects could not be read: ${error.message}`));
