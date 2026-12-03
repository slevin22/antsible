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


// =============================================================================
// Constants
// =============================================================================

const SYNC_POLL_MS = 1500;

const page = Object.fromEntries(
  ["count", "projects", "project-name", "project-owner", "project-about", "project-facts", "sync",
   "sync-output", "playbooks-section", "playbooks"].map((id) => [id, document.getElementById(id)]));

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

function stateOf(project) {
  const [status, words] = STATES[project.status.state] ?? [null, project.status.state];
  const when = project.status.at ? ` ${ago(Date.now() / 1000 - Date.parse(project.status.at) / 1000)}` : "";
  return { status, words: `${words}${when}` };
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
  const { status, words } = stateOf(project);
  const text = element("span", "home-run-text");
  text.append(element("span", "home-run-name", project.name), element("span", "small muted", words));
  row.append(statusShape(status), text, element("span"));
  return row;
}

function playbookRow(book) {
  const row  = element("div", "home-run");
  const text = element("span", "home-run-text");
  text.append(element("span", "home-run-name mono", book.path),
              element("span", "small muted", book.plays.filter(Boolean).join(" · ") || "Unnamed play"));
  row.append(statusShape("ok"), text, element("span", "small muted",
             `${book.plays.length} play${book.plays.length === 1 ? "" : "s"}`));
  return row;
}

function drawDetail(project) {
  const repository = project.repository;
  setText(page["project-name"], project.name);
  setText(page["project-owner"], project.owner ? `owned by ${project.owner}` : "");
  setText(page["project-about"], project.description);
  page["project-facts"].replaceChildren();
  if (repository.kind === "git") {
    fact(page["project-facts"], "Repository", repository.address);
    fact(page["project-facts"], "Branch", repository.branch ?? "the default branch");
  } else {
    fact(page["project-facts"], "Folder on the server", repository.path);
  }
  const { words } = stateOf(project);
  fact(page["project-facts"], "Files", words);
  if (project.status.commit) {
    fact(page["project-facts"], "Commit", `${project.status.commit.slice(0, 10)} · ${project.status.subject}`);
  }
  page.sync.hidden = !project.can_sync;
  page.sync.disabled = project.status.state === "syncing";
  page["sync-output"].hidden = project.status.state !== "failed";
  setText(page["sync-output"], project.status.message);

  const books = project.playbooks ?? [];
  page["playbooks-section"].hidden = false;
  page.playbooks.replaceChildren(...(books.length ? books.map(playbookRow)
    : [element("p", "empty", repository.kind === "git" && project.status.state !== "synced"
        ? "Playbooks appear once the project has synced." : "No playbooks found at the top or in playbooks/.")]));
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
  if (project.status.state === "syncing") setTimeout(refresh, SYNC_POLL_MS);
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
  drawBackdrops();
  const { organizations } = await readOrganizations();
  organization = chosenOrganization(organizations);
  page.sync.addEventListener("click", sync);
  addEventListener("hashchange", () => showChosen().catch(() => {}));
  await refresh();
}

start().catch((error) => setText(page.count, `Projects could not be read: ${error.message}`));
