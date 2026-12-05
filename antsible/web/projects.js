// The Projects page: an organization's projects, how each one's files were last synced, the
// playbooks in it, and syncing it for those who may.

// =============================================================================
// Imports
// =============================================================================

import { drawBackdrops }                                     from "./backdrop.js";
import { dataTable }                                         from "./datatable.js";
import { element, linkTo, setText, pageParts, addFact, sayProblem, emptyState }      from "./dom.js";
import { listRow, markCurrent }                              from "./listrow.js";
import { ago }                                               from "./homeview.js";
import { drawNavbar }                                        from "./navbar.js";
import { chosenOrganization, inOrganization, readOrganizations, readWritable } from "./orgs.js";
import { openLayout }                                        from "./layoutpanel.js";
import { reviewRemoval, removeMany, bulkOutcome }              from "./removal.js";
import { cloneMany }                                           from "./clone.js";
import { confirmAction }                                       from "./confirm.js";
import { fetchJson, send }                                   from "./session.js";
import { statusShape }                                        from "./shapes.js";
import { startPanels }                                       from "./panels.js";
import { openProjectForm }                                   from "./projectform.js";
import { colourLines }                                       from "./editor.js";
import { plural, timeNode }                                  from "./format.js";
import { popup }                                             from "./popup.js";
import { openAutoInterpret }                                 from "./autointerpret.js";
import { editReadme, readmeBlock }                           from "./readme.js";
import { openRoleFile, rolesBlock }                          from "./roles.js";


// =============================================================================
// Constants
// =============================================================================

const SYNC_POLL_MS = 1500;

const page = pageParts(["count", "projects", "project-name", "project-owner", "project-about", "project-facts", "sync",
   "playbooks-section", "playbooks", "new-project", "edit-project", "delete-project", "layout-project", "auto-project", "project-form", "children-section",
   "children", "playbook-view", "projects-table-section", "projects-table", "all-projects"]);

// The parts of the detail panel a playbook takes the place of while it is shown.
const DETAIL = ["project-about", "project-facts", "sync", "children-section", "playbooks-section", "projects-table-section"];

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
// What the tables join the projects with, read beside them (empty when that could not be read):
// every template and workflow the person may see, and each environment's name.
let templates    = [];
let workflows    = [];
let environmentNames = {};
// The tables, each kept while the same project is open so a search or sort survives a redraw.
let projectsTable = null;
let projectsLoaded = false;
let playbooksTable = null;
let childrenTable  = null;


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
  return { status: shape, words: `${words}${when}`, state: status.state };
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

// The address of a template or workflow of a project on Launch.
const launchAddress = (slug, item, workflow) =>
  `launch.html${inOrganization("", organization)}#${workflow ? "w:" : ""}${encodeURIComponent(slug)}/${encodeURIComponent(item.slug)}`;

// The sync state of a project's files, in its words without the age.
const stateWords = (project) => STATES[projectState(project).state]?.[1] ?? projectState(project).state;

// The most recent time any of a project's repositories was synced.
const lastSync = (project) => project.repositories.map((repository) => repository.status.at).filter(Boolean).sort().at(-1) ?? "";

const sourceOf = (repository) => (repository.kind === "git" ? repository.address : repository.path);

const PROJECT_COLUMNS = [
  { key: "name", label: "Name", fixed: true, value: (project) => project.name },
  { key: "source", label: "Source", className: "small mono", value: (project) => project.repositories.map(sourceOf),
    render: (project) => [project.repositories[0] ? sourceOf(project.repositories[0]) : "", project.repositories.length > 1 ? ` + ${plural(project.repositories.length - 1, "more repository", "more repositories")}` : ""].join("") },
  { key: "branch", label: "Branch", className: "small", value: (project) => project.repositories.filter((repository) => repository.kind === "git")
      .map((repository) => repository.branch ?? "the default branch") },
  { key: "state", label: "Sync state", value: stateWords, render: (project) => {
    const cell = element("span", "run-status");
    cell.append(statusShape(projectState(project).status), element("span", "small", stateWords(project)));
    return cell;
  } },
  { key: "synced", label: "Last sync", searched: false, value: lastSync, className: "small",
    render: (project) => timeNode(lastSync(project), { never: "Not synced yet" }) },
  { key: "templates", label: "Templates", number: true, searched: false, value: (project) => templates.filter((item) => item.project === project.slug).length },
  { key: "workflows", label: "Workflows", number: true, searched: false, value: (project) => workflows.filter((item) => item.project === project.slug).length },
  { key: "environment", label: "Environment", value: (project) => environmentNames[project.environment || "default"] ?? (project.environment || "Default") },
  { key: "owner", label: "Owner", value: (project) => project.owner ?? "", className: "small" },
];

const projectSyncing = (project) => project.repositories.some((repository) => repository.status.state === "syncing");

// The page's status line, after a bulk action on the table.
function say(text) {
  setText(page.count, text);
}

// Ticked projects named in a confirmation, up to twenty.
function nameList(rows) {
  const list = element("ul", "small removal-list");
  list.append(...rows.slice(0, 20).map((project) => element("li", "", project.name)));
  if (rows.length > 20) list.append(element("li", "muted", `and ${rows.length - 20} more`));
  return list;
}

async function syncProjects(rows, skipped) {
  const detail = element("div");
  detail.append(nameList(rows), element("p", "small muted", "Every repository of each is synced, which may take a while."));
  if (!await confirmAction(`Sync ${plural(rows.length, "project")}?`, detail, "Sync", "Cancel", false)) return false;
  const refused = [];
  let done = 0;
  for (const project of rows) {
    const result = await send("api/projects/sync", { org: organization, project: project.slug });
    if (result.ok) done += 1;
    else refused.push(`${project.name}: ${result.body?.error ?? `the server said ${result.status}`}`);
  }
  await refresh();
  say(bulkOutcome(`Syncing ${plural(done, "project")}.`, "project",
                  [[skipped, "already syncing, or not yours to sync"], [refused.length, `refused (${refused.join("; ")})`]]));
  return true;
}

async function cloneProjects(rows, skipped) {
  const result = await cloneMany(organization, { items: rows.map((project) => ({ name: project.name, file: project.file })),
                                                 noun: "project", nouns: "projects",
                                                 note: "Its templates, workflows and schedules are not copied. " });
  if (!result.made.length && !result.refused) return false;
  const text = bulkOutcome(result.made.length ? `Copied ${plural(result.made.length, "project")}.` : result.refused, "project",
                           [[skipped, "not yours to edit"]]);
  await refresh();
  // One copy is opened, as choosing a project does, so it can be edited.
  const made = result.made.length === 1 ? projects.find((project) => project.name === result.made[0].copy) : null;
  if (made) {
    history.replaceState(history.state, "", `#${encodeURIComponent(made.slug)}`);
    await showChosen();
  }
  say(text);
  return true;
}

async function deleteProjects(rows, skipped) {
  const result = await removeMany(organization, { items: rows.map((project) => ({ name: project.name, file: project.file })),
                                                  noun: "project", nouns: "projects",
                                                  note: "That is each project with its templates, workflows and schedules; repositories are not touched. " });
  if (!result.deleted && !result.refused) return false;
  await refresh();
  say(bulkOutcome(result.deleted ? `Deleted ${plural(result.deleted, "project")}.` : result.refused, "project", [[skipped, "not yours to delete"]]));
  return result.deleted > 0;
}

// Every project in the table engine, in the main panel while none is opened; choosing one sets
// the address, as its row in the side list does.
function drawProjectsTable() {
  // Null rows show the marching ant until the first answer.
  if (projectsTable) {
    projectsTable.draw(projectsLoaded ? projects : null);
    return;
  }
  const environmentOf = (project) => environmentNames[project.environment || "default"] ?? (project.environment || "Default");
  projectsTable = dataTable(page["projects-table"], projectsLoaded ? projects : null, {
    id: "projects", columns: PROJECT_COLUMNS, sort: "name", noun: "project", search: "Find projects",
    rowKey: (project) => project.slug, pick: (project) => { location.hash = `#${encodeURIComponent(project.slug)}`; },
    filters: [
      { key: "state", label: "Sync state", all: "Every sync state", options: (found) => [...new Set(found.map(stateWords))].sort().map((words) => [words, words]),
        match: (project, value) => stateWords(project) === value },
      { key: "environment", label: "Environment", options: (found) => [...new Set(found.map(environmentOf))].sort().map((name) => [name, name]),
        match: (project, value) => environmentOf(project) === value },
    ],
    // Several at once: sync, copy, delete. Each acts only on those the person may.
    select: {
      actions: [
        { text: "Sync", title: "Sync the ticked projects' repositories now",
          allowed: (project) => project.can_sync && !projectSyncing(project), run: syncProjects },
        { text: "Clone", title: "Copy the ticked projects (not their templates, workflows or schedules)",
          allowed: (project) => project.can_edit, run: cloneProjects },
        { text: "Delete", title: "Delete the ticked projects", danger: true,
          allowed: (project) => project.can_edit, run: deleteProjects },
      ],
    },
    empty: "No projects yet. A project says where playbooks come from: a Git repository or a folder on the server. Make one with New project.",
    howTo: "projects", noMatch: "No project matches these filters.",
  });
}

// The project's files that look like playbooks but could not be read, each opening to its problem.
let unreadableList = null;
function drawUnreadable(project, broken) {
  unreadableList ??= element("div", "unreadable-playbooks");
  if (unreadableList.parentNode !== page.playbooks.parentNode) page.playbooks.after(unreadableList);
  unreadableList.hidden = !broken.length;
  unreadableList.replaceChildren(...broken.map((book) => {
    const row  = element("p", "small");
    const link = element("a", "mono", book.path);
    link.href  = playbookAddress(project.slug, book);
    link.title = `Open ${book.path}`;
    row.append(link, ` could not be read (line ${book.line}): ${book.message} It cannot be run until it is fixed.`);
    return row;
  }));
}

// A project's playbooks: the templates that run each one linked (none stands out), and Make a
// template for those who may edit. Choosing a row opens the playbook.
function drawPlaybooks(project, named, waiting) {
  const runBy = (book) => templates.filter((item) => item.project === project.slug && item.playbook === book.path
                                                       && (item.repository === book.repository || !item.repository));
  const makeLink = (book) => {
    const make = element("a", "button", "Make a template");
    make.href  = inOrganization(`launch.html?${new URLSearchParams({
      make: "template", project: project.slug, repository: named ? book.repository : "", playbook: book.path,
      play: book.plays.find(Boolean) ?? "" })}`, organization);
    make.title = `Make a template that runs ${book.path}`;
    return make;
  };
  const columns = [
    { key: "file", label: "File", fixed: true, className: "mono", value: (book) => book.path },
    ...(named ? [{ key: "repository", label: "Repository", className: "small", value: (book) => book.repository }] : []),
    { key: "plays", label: "Plays", value: (book) => book.plays.filter(Boolean), className: "small",
      render: (book) => (book.plays.filter(Boolean).join(" · ") || "Unnamed play") },
    { key: "count", label: "Play count", number: true, searched: false, value: (book) => book.plays.length },
    { key: "runby", label: "Run by", value: (book) => runBy(book).map((item) => item.name), sortValue: (book) => runBy(book).length,
      render: (book) => {
        const users = runBy(book);
        if (!users.length) return element("span", "small muted", "No template");
        const links = element("span", "link-list");
        links.append(...users.map((item) => linkTo(item.name, launchAddress(project.slug, item, false), `Open ${item.name} on Launch`)));
        return links;
      } },
  ];
  // Files meant as playbooks that do not read: said in the count, and listed under the table.
  const broken = project.unreadable ?? [];
  drawUnreadable(project, broken);
  const key = [project.slug, named, waiting, project.can_edit, broken.length].join("|");
  if (playbooksTable?.key === key) {
    playbooksTable.table.draw(project.playbooks ?? []);
    return;
  }
  playbooksTable = { key, table: dataTable(page.playbooks, project.playbooks ?? [], {
    id: named ? "playbooks-named" : "playbooks", columns, sort: "file", noun: "playbook" + (broken.length ? `, ${broken.length} that could not be read` : ""),
    nouns: "playbooks" + (broken.length ? `, ${broken.length} that could not be read` : ""), search: "Find playbooks",
    rowKey: (book) => `${book.repository}/${book.path}`, pick: (book) => { location.hash = playbookAddress(project.slug, book); },
    actions: project.can_edit ? (book) => [makeLink(book)] : null,
    // Those who may edit can make templates from several playbooks at once, in Auto interpret.
    select: { noun: "playbook", label: (book) => book.path,
              actions: project.can_edit ? [{ text: "Make templates", title: "Open Auto interpret with only the ticked playbooks ticked",
                                             allowed: () => true,
                                             run: (rows) => { openAutoPanel(project, rows.map((book) => `${book.repository}/${book.path}`)); return true; } }] : [] },
    filters: [
      ...(named ? [{ key: "repository", label: "Repository", options: (found) => [...new Set(found.map((book) => book.repository))].sort().map((name) => [name, name]),
                     match: (book, value) => book.repository === value }] : []),
      { key: "bare", label: "Not run by a template", kind: "tick", match: (book) => runBy(book).length === 0 },
    ],
    empty: waiting ? "Playbooks appear once the project has synced." : "No playbooks found at the top or in playbooks/.",
    howTo: "projects", noMatch: "No playbook matches these filters.",
  }) };
}

// A project's templates and workflows, each linking to its page on Launch.
function drawChildren(project) {
  const rows = [...(project.templates ?? []).map((item) => ({ ...item, workflow: false })),
                ...(project.workflows ?? []).map((item) => ({ ...item, workflow: true }))];
  if (childrenTable?.slug === project.slug) {
    childrenTable.table.draw(rows);
    return;
  }
  const kind = (item) => (item.workflow ? "Workflow" : "Template");
  childrenTable = { slug: project.slug, table: dataTable(page.children, rows, {
    select: {},
    id: "project-children", noun: "template or workflow", nouns: "templates and workflows", sort: "name", search: "Find templates and workflows",
    rowKey: (item) => `${kind(item)}/${item.slug}`, pick: (item) => { location.href = launchAddress(project.slug, item, item.workflow); },
    columns: [
      { key: "name", label: "Name", fixed: true, value: (item) => item.name,
        render: (item) => {
          const link = linkTo(item.name, launchAddress(project.slug, item, item.workflow), `Open ${item.name} on Launch`);
          if (!item.problem) return link;
          const wrap = element("span", "link-list");
          wrap.append(link, element("span", "small", `⚠ ${item.problem}`));
          return wrap;
        } },
      { key: "kind", label: "Kind", value: kind },
      { key: "group", label: "Group", value: (item) => item.group.join(" / "), className: "small" },
    ],
    filters: [
      { key: "kind", label: "Kind", all: "Every kind", options: () => [["Template", "Template"], ["Workflow", "Workflow"]], match: (item, value) => kind(item) === value },
      { key: "group", label: "Group", options: (found) => [...new Set(found.map((item) => item.group.join(" / ")).filter(Boolean))].sort().map((name) => [name, name]),
        match: (item, value) => item.group.join(" / ") === value },
    ],
    empty: "No templates or workflows yet. Open a playbook below and choose Make a template.", howTo: "templates/making-one",
    noMatch: "No template or workflow matches these filters.",
  }) };
}

// Forms open in a pop-up over the page, so the project or the table stays in view beneath.
let formBox   = null;
let formTitle = null;
// Closed by the page itself (a redraw after saving), not by the person: nothing to refresh.
let quietClose = false;

function closeForm() {
  if (formBox?.isOpen()) {
    quietClose = true;
    formBox.close();
  }
  page["project-form"].replaceChildren();
  // Also what draws the project's details again after a playbook was shown in their place.
  for (const id of DETAIL) page[id].classList.remove("away");
}

function openBox(title) {
  setText(formTitle, title);
  page["project-form"].hidden = false;
  formBox.open();
}

// The repository's layout, in the pop-up.
function openLayoutPanel(project) {
  openBox(`Layout of ${project.name}`);
  openLayout(page["project-form"], organization, project, async (saved) => {
    closeForm();
    if (saved) await refresh();
    else drawDetail(project);
  });
}

// Every playbook made a template and every inventory file an inventory, those ticked, in the pop-up.
// ``only`` (playbook keys) starts just those ticked.
function openAutoPanel(project, only = null) {
  openBox(`Auto interpret ${project.name}`);
  openAutoInterpret(page["project-form"], organization, project, async (saved) => {
    closeForm();
    if (saved) await refresh();
    else drawDetail(project);
  }, only).catch((error) => setText(page["project-form"], `It could not be opened: ${error.message}`));
}

// Deleting a project removes its folder: its file, templates, workflows and schedules.
function openRemoval(project) {
  openBox(`Delete ${project.name}`);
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
  openBox(project ? `Edit ${project.name}` : "New project");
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
  page["edit-project"].hidden = page["delete-project"].hidden = page["auto-project"].hidden = !project.can_edit;
  page["layout-project"].hidden = false;
  page["children-section"].hidden = false;
  drawChildren(project);
  const named = project.repositories.length > 1;
  setText(page["project-name"], project.name);
  setText(page["project-owner"], project.owner ? `owned by ${project.owner}` : "");
  setText(page["project-about"], project.description);
  page["project-about"].hidden = page["project-facts"].hidden = false;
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

  const waiting = project.repositories.some((repository) => repository.kind === "git" && repository.status.state !== "synced");
  page["playbooks-section"].hidden = false;
  drawPlaybooks(project, named, waiting);
}

// One playbook in place of the project's details: its plays, the templates that run it, and
// its text, coloured, with line numbers.
async function showPlaybook(slug, book) {
  const found = await fetchJson(inOrganization(`api/playbook?project=${encodeURIComponent(slug)}`
    + `&repository=${encodeURIComponent(book.repository)}&path=${encodeURIComponent(book.path)}`, organization));
  for (const id of DETAIL) page[id].classList.add("away");
  page["edit-project"].hidden = page["delete-project"].hidden = page["layout-project"].hidden = page["auto-project"].hidden = true;
  const view = page["playbook-view"];
  view.hidden = false;
  const back = element("a", "", `← ${shownProject?.name ?? slug}`);
  back.href  = `#${encodeURIComponent(slug)}`;
  const facts = element("dl", "facts");
  const add = (term, value) => addFact(facts, term, value);
  if (found.named) add("Repository", found.repository);
  if (found.problems?.length) {
    add("Problem", found.problems.map((item) => `Line ${item.line}: ${item.message}`).join(" "));
    add("Plays", "None: it cannot be run until it is fixed");
  } else add("Plays", found.plays.filter(Boolean).join(" · ") || "Unnamed play");
  const users = element("span", "link-list");
  for (const template of found.templates) {
    const link = element("a", "", template.name);
    link.href  = `launch.html${inOrganization("", organization)}#${encodeURIComponent(slug)}/${encodeURIComponent(template.slug)}`;
    users.append(link);
  }
  add("Run by", found.templates.length ? users : "No template runs it yet");
  // A template that runs this playbook, its form filled in on the Launch page.
  const actions = element("div", "form-actions");
  if (shownProject?.can_edit && !found.problems?.length) {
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
    const row = element("div", found.problems?.some((item) => item.line === index + 1) ? "code-line problem" : "code-line");
    const body = element("span", "code-text");
    body.append(...colourLines(text));
    row.append(element("span", "code-number", String(index + 1)), body);
    return row;
  }));
  if (found.cut) code.append(element("p", "small muted", "The playbook is longer than shown here."));
  // Its readme, short until opened, with a way to write or change it in the pop-up.
  const readme = readmeBlock(found.readme, () => {
    openBox(`Readme of ${book.path}`);
    editReadme(page["project-form"], organization, { project: slug, repository: book.repository, path: book.path },
               found.readme, (saved) => {
                 closeForm();
                 if (saved) showPlaybook(slug, book).catch(() => {});
               });
  });
  // The roles it loads, each file opened in the pop-up: changed there, or read where it cannot be.
  const ask   = { project: slug, repository: book.repository, path: book.path };
  const roles = rolesBlock(found.roles, (file) => {
    openBox(`Role file ${file}`);
    openRoleFile(page["project-form"], organization, ask, file, (saved) => {
      closeForm();
      if (saved) showPlaybook(slug, book).catch(() => {});
    });
  });
  view.replaceChildren(back, element("h3", "mono", found.path), facts, actions, ...(readme ? [readme] : []), code,
                       ...(roles ? [roles] : []));
}

async function showChosen() {
  const slug = chosenSlug();
  page["playbook-view"].hidden = true;
  markCurrent(page.projects, "slug", slug);
  // No project opened: the table of them all, in the main panel.
  const opened = projects.some((project) => project.slug === slug);
  page["projects-table-section"].hidden = opened;
  page["all-projects"].hidden = !opened;
  if (!opened) {
    setText(page["project-name"], "Projects");
    setText(page["project-owner"], "");
    closeForm();
    for (const id of ["edit-project", "delete-project", "layout-project", "auto-project", "sync", "project-about", "project-facts", "children-section", "playbooks-section"]) page[id].hidden = true;
    drawProjectsTable();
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
  const optional = (path, fallback) => fetch(inOrganization(path, organization))
    .then((response) => (response.ok ? response.json() : fallback)).catch(() => fallback);
  let found;
  [projects, found, workflows, templates] = await Promise.all([
    fetchJson(inOrganization("api/projects", organization)), optional("api/environments", { environments: [] }),
    optional("api/workflows", []), optional("api/templates", [])]);
  projectsLoaded = true;
  environmentNames = Object.fromEntries((found.environments ?? []).map((item) => [item.slug, item.name]));
  setText(page.count, `${plural(projects.length, "project")}`);
  page.projects.replaceChildren(...(projects.length ? projects.map(projectRow)
    : [emptyState("No projects yet. A project says where playbooks come from: a Git repository or a folder on the server. Make one with New project.", "projects")]));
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
  drawProjectsTable();
  page.sync.addEventListener("click", sync);
  page["new-project"].addEventListener("click", () => openForm(null));
  // Only for those who may save one: others would fill in the form and be refused.
  // The pop-up the forms open in. Closed with its ×, Escape or a form's own Cancel; closing it
  // by hand drops a form half filled in, and the page is drawn again as it was.
  formTitle = element("h2", "", "");
  const holder = element("div", "popup-content");
  holder.append(formTitle, page["project-form"]);
  formBox = popup(holder, { label: "Project", closed: () => {
    page["project-form"].replaceChildren();
    if (!quietClose) refresh().catch(() => {});
    quietClose = false;
  } });
  readWritable(organization).then((writable) => { page["new-project"].hidden = !writable.organization; });
  page["edit-project"].addEventListener("click", () => openForm(shownProject));
  page["delete-project"].addEventListener("click", () => openRemoval(shownProject));
  page["layout-project"].addEventListener("click", () => openLayoutPanel(shownProject));
  page["auto-project"].addEventListener("click", () => openAutoPanel(shownProject));
  addEventListener("hashchange", () => showChosen().catch(() => {}));
  await refresh();
}

start().catch((error) => setText(page.count, `Projects could not be read: ${error.message}`));
