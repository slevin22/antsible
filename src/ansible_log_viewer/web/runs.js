// The Runs page: every run in the organization, newest first, found by playbook, project and
// state. Each row opens its run.

// =============================================================================
// Imports
// =============================================================================

import { actionRow, rowButton }                              from "./actionrow.js";
import { drawBackdrops }                                     from "./backdrop.js";
import { element, formatSeconds, linkTo, pageParts, setText } from "./dom.js";
import { RUN_STATES, ago, filterRuns, outcomeOf }            from "./homeview.js";
import { drawNavbar }                                        from "./navbar.js";
import { chosenOrganization, inOrganization, readOrganizations } from "./orgs.js";
import { goToLogin, send }                                   from "./session.js";
import { statusShape }                                       from "./shapes.js";
import { startPanels }                                       from "./panels.js";
import { confirmAction }                                     from "./confirm.js";
import { plural }                                            from "./format.js";


// =============================================================================
// Constants
// =============================================================================

const REFRESH_MS = 5000;
const MAX_SHOWN  = 500;

const page = pageParts(["search", "project", "states", "count", "runs", "select", "delete-selected", "clear", "queue-section", "queue-why", "queue"]);

const filters = { state: "all", project: "", text: "" };
let organization = "";
let runs         = [];
// Runs this page asked to cancel, so their buttons stay "Cancelling…" until they end.
const cancelling = new Set();
// Choosing runs to delete.
let selecting = false;
const chosen  = new Set();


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
  if (selecting) {
    const pick = element("input", "runs-pick");
    pick.type     = "checkbox";
    pick.disabled = !run.can_delete;
    pick.checked  = chosen.has(run.id);
    pick.setAttribute("aria-label", `Choose ${run.playbook}, started ${ago(now - run.started)}, to delete`);
    pick.title = run.can_delete ? "" : run.outcome === "running" ? "A running run cannot be deleted" : "You may not delete this run";
    pick.addEventListener("change", () => {
      if (pick.checked) chosen.add(run.id);
      else chosen.delete(run.id);
      drawActions();
    });
    item.append(pick);
  }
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

function drawActions() {
  const deletable = runs.filter((run) => run.can_delete).length;
  page.select.hidden = !deletable;
  page.select.textContent = selecting ? "Done" : "Select";
  page["delete-selected"].hidden = !selecting;
  page["delete-selected"].disabled = !chosen.size;
  page["delete-selected"].textContent = chosen.size ? `Delete ${plural(chosen.size, "run")}` : "Delete";
  page.clear.hidden = !deletable;
}

async function deleteRuns(ids) {
  const sure = await confirmAction(`Delete ${plural(ids.length, "run")}?`,
    "Their logs and records are removed for good. This cannot be undone.", "Delete");
  if (!sure) return;
  const result = await send("api/runs/delete", { org: organization, runs: ids });
  chosen.clear();
  selecting = false;
  setText(page.count, result.ok ? `Deleted ${result.body.deleted}.` : result.body.error ?? "They could not be deleted.");
  await refresh();
}

async function clearHistory() {
  const count = runs.filter((run) => run.can_delete).length;
  const sure  = await confirmAction("Clear the run history?",
    `All ${count} finished run${count === 1 ? "" : "s"} you may delete in this organization go, with their logs. Running runs stay. This cannot be undone.`,
    "Clear history");
  if (!sure) return;
  const result = await send("api/runs/clear", { org: organization });
  chosen.clear();
  selecting = false;
  setText(page.count, result.ok ? `Deleted ${result.body.deleted}.` : result.body.error ?? "The history could not be cleared.");
  await refresh();
}

function draw() {
  drawStates();
  const now   = Date.now() / 1000;
  const found = filterRuns(runs, filters.state, filters.project, filters.text);
  setText(page.count, found.length === runs.length
    ? `${plural(runs.length, "run")}`
    : `${found.length} of ${runs.length} runs`);
  page.runs.classList.toggle("cancellable", found.some((run) => run.can_cancel));
  page.runs.classList.toggle("selecting", selecting);
  drawActions();
  page.runs.replaceChildren(...(found.length
    ? found.slice(0, MAX_SHOWN).map((run) => row(run, now))
    : [element("p", "empty", runs.length ? "No runs match these filters." : "No runs yet.")]));
}


// =============================================================================
// Loading
// =============================================================================

// Runs waiting for a slot: each with its place in the whole line, and why it waits.
function ordinal(place) {
  const tail = place % 100 >= 11 && place % 100 <= 13 ? "th" : ({ 1: "st", 2: "nd", 3: "rd" }[place % 10] ?? "th");
  return `${place}${tail}`;
}

async function drawQueue() {
  const response = await fetch(inOrganization("api/queue", organization));
  const queue = response.ok ? await response.json() : { waiting: [] };
  page["queue-section"].hidden = !queue.waiting.length;
  if (!queue.waiting.length) return;
  setText(page["queue-why"], `Waiting for one of ${plural(queue.slots, "run slot")}: ${queue.running} going now.`);
  page.queue.replaceChildren(...queue.waiting.map((item) => {
    const actions = [];
    if (item.can_move) {
      const next = rowButton("Run next", "Move it ahead of the other runs waiting");
      next.addEventListener("click", async () => {
        const result = await send("api/queue/next", { org: organization, run: item.run });
        if (!result.ok) setText(page.count, result.body.error);
        await drawQueue();
      });
      actions.push(next);
    }
    if (item.can_cancel) {
      const cancel = rowButton("Cancel", "Take it out of the line; it never starts");
      cancel.addEventListener("click", async () => {
        const result = await send("api/runs/cancel", { org: organization, run: item.run });
        if (!result.ok) setText(page.count, result.body.error);
        await drawQueue();
      });
      actions.push(cancel);
    }
    const name = linkTo(item.template, `launch.html${inOrganization("", organization)}#${encodeURIComponent(item.project_slug)}/${encodeURIComponent(item.template_slug)}`,
                        `Open ${item.template} on Launch`);
    name.className = "home-run-name";
    return actionRow({ mark: statusShape("pending"), label: item.template, actions, body: [name,
      element("span", "small muted", `${ordinal(item.place)} in line · ${item.project} · started by ${item.who}`)] });
  }));
}

async function refresh() {
  drawQueue().catch(() => {});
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
  page.select.addEventListener("click", () => {
    selecting = !selecting;
    chosen.clear();
    draw();
  });
  page["delete-selected"].addEventListener("click", () => deleteRuns([...chosen]));
  page.clear.addEventListener("click", clearHistory);
  drawBackdrops();
  const { organizations } = await readOrganizations();
  organization = chosenOrganization(organizations);
  page.search.addEventListener("input", () => { filters.text = page.search.value; draw(); });
  page.project.addEventListener("change", () => { filters.project = page.project.value; draw(); });
  refresh();
}

start();
