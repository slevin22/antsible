// The Runs page: every run in the organization, newest first, found by playbook, project and
// state. Each row opens its run.

// =============================================================================
// Imports
// =============================================================================

import { drawBackdrops }                                     from "./backdrop.js";
import { element, formatSeconds, setText }                   from "./dom.js";
import { RUN_STATES, ago, filterRuns, outcomeOf }            from "./homeview.js";
import { drawNavbar }                                        from "./navbar.js";
import { chosenOrganization, inOrganization, readOrganizations } from "./orgs.js";
import { goToLogin, send }                                   from "./session.js";
import { statusShape }                                       from "./shapes.js";
import { startPanels }                                       from "./panels.js";


// =============================================================================
// Constants
// =============================================================================

const REFRESH_MS = 5000;
const MAX_SHOWN  = 500;

const page = Object.fromEntries(["search", "project", "states", "count", "runs"]
  .map((id) => [id, document.getElementById(id)]));

const filters = { state: "all", project: "", text: "" };
let organization = "";
let runs         = [];
// Runs this page asked to cancel, so their buttons stay "Cancelling…" until they end.
const cancelling = new Set();


// =============================================================================
// Drawing
// =============================================================================

function row(run, now) {
  const link = element("a", "home-run runs-row");
  link.href  = `run.html${inOrganization("", organization)}#${encodeURIComponent(run.id)}`;
  const running = run.outcome === "running";
  const { status, text } = running ? { status: "running", text: "Running" } : outcomeOf(run);
  const when = new Date(run.started * 1000);
  link.title = when.toLocaleString();

  const name = element("span", "home-run-text");
  name.append(element("span", "home-run-name", run.playbook),
              element("span", "small muted",
                      run.project_name ?? run.project ?? (run.organization === null ? "No organization" : "")));
  const took = run.ended ? formatSeconds(run.ended - run.started)
             : running   ? formatSeconds(now - run.started) : "";
  link.append(statusShape(status), name, element("span", "small", text),
              element("span", "small muted home-run-when", [ago(now - run.started), took].filter(Boolean).join(" · ")));
  const item = element("div", "runs-item");
  if (!run.can_cancel) {
    item.append(link, element("span"));
    return item;
  }
  const cancel = element("button", "button runs-cancel", cancelling.has(run.id) ? "Cancelling…" : "Cancel");
  cancel.disabled = cancelling.has(run.id);
  cancel.setAttribute("aria-label", `Cancel ${run.playbook}`);
  cancel.addEventListener("click", async () => {
    cancel.disabled = true;
    const result = await send("api/runs/cancel", { org: organization, run: run.id });
    if (result.ok) cancelling.add(run.id);
    setText(cancel, result.ok ? "Cancelling…" : "Could not cancel");
    cancel.title = result.ok ? "" : result.body.error ?? "";
  });
  item.append(link, cancel);
  return item;
}

function drawStates() {
  page.states.replaceChildren(...RUN_STATES.map(([name, label]) => {
    const button = element("button", "", label);
    button.setAttribute("aria-pressed", String(filters.state === name));
    button.addEventListener("click", () => { filters.state = name; draw(); });
    return button;
  }));
}

// Projects by folder name, shown by their names, alphabetically.
function projectsIn(found) {
  const names = new Map(found.filter((run) => run.project)
                             .map((run) => [run.project, run.project_name ?? run.project]));
  return [...names].sort(([, a], [, b]) => a.localeCompare(b));
}

function option(value, text) {
  const node = element("option", "", text);
  node.value = value;
  return node;
}

function drawProjects() {
  const projects = projectsIn(runs);
  const keep     = filters.project;
  page.project.replaceChildren(option("", "Every project"),
                               ...projects.map(([slug, name]) => option(slug, name)));
  page.project.value  = projects.some(([slug]) => slug === keep) ? keep : "";
  page.project.hidden = projects.length === 0;
}

function draw() {
  drawStates();
  const now   = Date.now() / 1000;
  const found = filterRuns(runs, filters.state, filters.project, filters.text);
  setText(page.count, found.length === runs.length
    ? `${runs.length} run${runs.length === 1 ? "" : "s"}`
    : `${found.length} of ${runs.length} runs`);
  page.runs.classList.toggle("cancellable", found.some((run) => run.can_cancel));
  page.runs.replaceChildren(...(found.length
    ? found.slice(0, MAX_SHOWN).map((run) => row(run, now))
    : [element("p", "empty", runs.length ? "No runs match these filters." : "No runs yet.")]));
}


// =============================================================================
// Loading
// =============================================================================

async function refresh() {
  try {
    const response = await fetch(inOrganization("api/runs", organization));
    if (response.status === 401) goToLogin();
    if (!response.ok) throw new Error(String(response.status));
    runs = await response.json();
    drawProjects();
    draw();
  } catch (error) {
    setText(page.count, `Cannot reach Antsible: ${error.message}. Trying again.`);
  }
  setTimeout(refresh, REFRESH_MS);
}

async function start() {
  drawNavbar("runs");
  startPanels("runs");
  drawBackdrops();
  const { organizations } = await readOrganizations();
  organization = chosenOrganization(organizations);
  page.search.addEventListener("input", () => { filters.text = page.search.value; draw(); });
  page.project.addEventListener("change", () => { filters.project = page.project.value; draw(); });
  refresh();
}

start();
