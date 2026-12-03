// The Projects page: an organization's projects, how each one's files were last synced, the
// playbooks in it, and syncing it for those who may.

// =============================================================================
// Imports
// =============================================================================

import { drawBackdrops }                                     from "./backdrop.js";
import { element, setText }                                  from "./dom.js";
import { ago }                                               from "./homeview.js";
import { drawNavbar }                                        from "./navbar.js";
import { chosenOrganization, inOrganization, readOrganizations } from "./orgs.js";
import { goToLogin, send }                                   from "./session.js";
import { statusShape }                                       from "./shapes.js";
import { startPanels }                                       from "./panels.js";


// =============================================================================
// Constants
// =============================================================================

const SYNC_POLL_MS = 1500;

const page = Object.fromEntries(
  ["count", "projects", "project-name", "project-owner", "project-about", "project-facts", "sync",
   "playbooks-section", "playbooks"].map((id) => [id, document.getElementById(id)]));

// How each sync state is marked and said.
const STATES = {
  "never"   : [null,      "Not synced yet"],
  "syncing" : ["running", "Syncing…"],
  "synced"  : ["ok",      "Synced"],
  "failed"  : ["failed",  "Sync failed"],
  "in place": ["ok",      "Read in place"],
};

let organization = "";
let projects     = [];


// =============================================================================
// Helpers
// =============================================================================

async function fetchJson(path) {
  const response = await fetch(path);
  if (response.status === 401) goToLogin(`projects.html${location.search}`);
  if (!response.ok) throw new Error(String(response.status));
  return response.json();
}

function chosenSlug() {
  return decodeURIComponent(location.hash.slice(1));
}

// Which state speaks for a whole project: the most urgent of its repositories'.
const URGENCY = ["failed", "syncing", "never", "synced", "in place"];

function stateOf(status) {
  const [shape, words] = STATES[status.state] ?? [null, status.state];
  const when = status.at ? ` ${ago(Date.now() / 1000 - Date.parse(status.at) / 1000)}` : "";
  return { status: shape, words: `${words}${when}` };
}

function projectState(project) {
  const states = project.repositories.map((repository) => repository.status);
  return stateOf(states.sort((a, b) => URGENCY.indexOf(a.state) - URGENCY.indexOf(b.state))[0]);
}

function fact(list, term, value) {
  if (!value) return;
  list.append(element("dt", "", term), element("dd", "", value));
}


// =============================================================================
// Drawing
// =============================================================================

function projectRow(project) {
  const row  = element("a", "home-run file-row");
  row.href   = `#${encodeURIComponent(project.slug)}`;
  row.dataset.slug = project.slug;
  const { status, words } = projectState(project);
  const count = project.repositories.length;
  const text  = element("span", "home-run-text");
  text.append(element("span", "home-run-name", project.name),
              element("span", "small muted", count > 1 ? `${count} repositories · ${words}` : words));
  row.append(statusShape(status), text, element("span"));
  return row;
}

function playbookRow(book, named) {
  const row  = element("div", "home-run");
  const text = element("span", "home-run-text");
  text.append(element("span", "home-run-name mono", named ? `${book.repository} / ${book.path}` : book.path),
              element("span", "small muted", book.plays.filter(Boolean).join(" · ") || "Unnamed play"));
  row.append(statusShape("ok"), text, element("span", "small muted",
             `${book.plays.length} play${book.plays.length === 1 ? "" : "s"}`));
  return row;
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
  return node;
}

function drawDetail(project) {
  const named = project.repositories.length > 1;
  setText(page["project-name"], project.name);
  setText(page["project-owner"], project.owner ? `owned by ${project.owner}` : "");
  setText(page["project-about"], project.description);
  page["project-facts"].replaceChildren(...project.repositories.map((repository) => repositoryNode(repository, named)));
  page.sync.hidden   = !project.can_sync;
  page.sync.disabled = project.repositories.some((repository) => repository.status.state === "syncing");

  const books   = project.playbooks ?? [];
  const waiting = project.repositories.some((repository) => repository.kind === "git" && repository.status.state !== "synced");
  page["playbooks-section"].hidden = false;
  page.playbooks.replaceChildren(...(books.length ? books.map((book) => playbookRow(book, named))
    : [element("p", "empty", waiting ? "Playbooks appear once the project has synced."
                                     : "No playbooks found at the top or in playbooks/.")]));
}

async function showChosen() {
  const slug = chosenSlug();
  for (const row of page.projects.querySelectorAll("[data-slug]")) {
    row.setAttribute("aria-current", String(row.dataset.slug === slug));
  }
  if (!projects.some((project) => project.slug === slug)) {
    setText(page["project-name"], projects.length ? "Choose a project" : "No projects yet");
    return;
  }
  const project = await fetchJson(inOrganization(`api/project?slug=${encodeURIComponent(slug)}`, organization));
  drawDetail(project);
  if (project.repositories.some((repository) => repository.status.state === "syncing")) {
    setTimeout(refresh, SYNC_POLL_MS);
  }
}


// =============================================================================
// Loading
// =============================================================================

async function refresh() {
  projects = await fetchJson(inOrganization("api/projects", organization));
  setText(page.count, `${projects.length} project${projects.length === 1 ? "" : "s"}`);
  page.projects.replaceChildren(...(projects.length ? projects.map(projectRow)
    : [element("p", "empty", "No projects yet. Each lives in projects/<name>/project.yml.")]));
  if (!location.hash && projects.length) {
    history.replaceState(history.state, "", `#${encodeURIComponent(projects[0].slug)}`);
  }
  await showChosen();
}

async function sync() {
  page.sync.disabled = true;
  const result = await send("api/projects/sync", { org: organization, project: chosenSlug() });
  if (!result.ok) setText(page["project-about"], result.body.error ?? `The server said ${result.status}.`);
  await refresh();
}

async function start() {
  drawNavbar("projects");
  startPanels("projects");
  drawBackdrops();
  const { organizations } = await readOrganizations();
  organization = chosenOrganization(organizations);
  page.sync.addEventListener("click", sync);
  addEventListener("hashchange", () => showChosen().catch(() => {}));
  await refresh();
}

start().catch((error) => setText(page.count, `Projects could not be read: ${error.message}`));
