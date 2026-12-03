// A workflow run: its steps as a graph, each step's state, and its runs, kept current while it
// goes on. Choosing a step opens its run.

// =============================================================================
// Imports
// =============================================================================

import { drawBackdrops }                                         from "./backdrop.js";
import { element, formatSeconds, setText, pageParts, linkTo, sayProblem }    from "./dom.js";
import { drawGraph }                                             from "./graph.js";
import { drawNavbar }                                            from "./navbar.js";
import { chosenOrganization, inOrganization, readOrganizations } from "./orgs.js";
import { startPanels }                                           from "./panels.js";
import { fetchJson, send }                                       from "./session.js";
import { statusShape }                                           from "./shapes.js";
import { plural, dateText }                                                from "./format.js";


// =============================================================================
// Constants
// =============================================================================

const POLL_MS    = 1000;
const IDLE_MS    = 10000;
const STATE_TEXT = { running: "Running", succeeded: "Succeeded", failed: "Failed",
                     cancelled: "Cancelled", interrupted: "Interrupted" };
const SHAPE      = { running: "running", succeeded: "ok", failed: "failed", cancelled: "skipped",
                     "not needed": "skipped", skipped: "skipped", waiting: null, interrupted: "failed" };

const page = pageParts(["all-runs", "run-state", "elapsed", "workflow-name", "headline", "cancel", "delete-run", "watch", "again", "problem", "steps",
   "asked", "others", "graph"]);

let organization = "";
let drawnKey     = "";


// =============================================================================
// Helpers
// =============================================================================

const runId = () => decodeURIComponent(location.hash.slice(1));

function seconds(from, to) {
  const start = Date.parse(from);
  const end   = to ? Date.parse(to) : Date.now();
  return Number.isNaN(start) ? "" : formatSeconds(Math.max(0, (end - start) / 1000));
}

function headline(run) {
  const states = Object.values(run.steps).map((step) => step.state);
  const count  = (state) => states.filter((item) => item === state).length;
  if (run.state === "running") return `${count("running")} running, ${count("succeeded")} of ${states.length} done`;
  if (run.state === "succeeded") {
    const failed = count("failed");
    return failed ? `Succeeded: ${failed} failed step${failed === 1 ? " was" : "s were"} handled by later steps`
                  : "All needed steps succeeded";
  }
  if (run.state === "cancelled") return `Cancelled by ${run.cancelled_by}`;
  if (run.state === "interrupted") return "Antsible stopped while this ran";
  return `${plural(count("failed"), "step")} failed`;
}

function runAddress(run) {
  return `run.html${inOrganization("", organization)}#${encodeURIComponent(run)}`;
}


// =============================================================================
// Drawing
// =============================================================================

function stepRow(name, step) {
  const row  = element(step.run ? "a" : "div", "home-run file-row");
  if (step.run) row.href = runAddress(step.run);
  const text = element("span", "home-run-text");
  text.append(element("span", "home-run-name", name),
              element("span", "small muted", [step.state, step.message].filter(Boolean).join(" · ")));
  row.append(statusShape(SHAPE[step.state] ?? null), text,
             element("span", "small muted", step.started ? seconds(step.started, step.ended) : ""));
  return row;
}

function draw(run) {
  setText(page["run-state"], STATE_TEXT[run.state] ?? run.state);
  page["run-state"].className = run.state;
  setText(page.elapsed, seconds(run.started_at, run.ended_at));
  setText(page["workflow-name"], run.definition.name);
  document.title = `${run.definition.name} · Workflow · Antsible`;
  page["all-runs"].href = `runs.html${inOrganization("", organization)}`;
  setText(page.headline, headline(run));
  page.cancel.hidden = !run.can_cancel || run.state !== "running";
  page["delete-run"].hidden = !run.can_delete || ["running", "waiting for approval", "waiting"].includes(run.state);
  // Watch live: the running step's own page, following the workflow on to each next step.
  const active = Object.values(run.steps).find((step) => step.state === "running" && step.run);
  page.watch.hidden = !active;
  if (active) {
    const address = new URLSearchParams(inOrganization("", organization).slice(1));
    address.set("follow", "1");
    page.watch.href = `run.html?${address}#${encodeURIComponent(active.run)}`;
  }
  page.again.hidden  = run.state === "running";
  page.again.href    = `launch.html${inOrganization("", organization)}#w:${run.project}/${run.workflow}`;
  page.steps.replaceChildren(...run.definition.steps.map((step) => stepRow(step.name, run.steps[step.name])));
  const asked = page.asked;
  asked.replaceChildren();
  const add = (term, value) => value && asked.append(element("dt", "", term), element("dd", "", value));
  const place = inOrganization("", organization);
  const link  = linkTo;
  const addLink = (term, node) => {
    const holder = element("dd");
    holder.append(node);
    asked.append(element("dt", "", term), holder);
  };
  addLink("Workflow", link(run.definition.name, `launch.html${place}#w:${encodeURIComponent(run.project)}/${encodeURIComponent(run.workflow)}`));
  addLink("Project", link(run.definition.project_name, `projects.html${place}#${encodeURIComponent(run.project)}`));
  add("Started by", run.who);
  add("Preset", run.preset);
  for (const [name, value] of Object.entries(run.answers)) add(name, Array.isArray(value) ? value.join(", ") : String(value));
  for (const name of run.secret_names) add(name, "given, never kept");
  const key = JSON.stringify(run.steps);
  if (key !== drawnKey) {
    drawnKey = key;
    drawGraph(page.graph, run.definition.steps, run.steps, (step) => {
      const found = run.steps[step.name];
      if (found?.run) location.href = runAddress(found.run);
    }, null, { layout: run.definition.layout, notes: run.definition.notes });
  }
}

function drawOthers(runs) {
  page.others.replaceChildren(...runs.slice(0, 20).map((run) => {
    const row = element("a", "home-run file-row");
    row.href  = `workflow.html${inOrganization("", organization)}#${encodeURIComponent(run.id)}`;
    row.setAttribute("aria-current", String(run.id === runId()));
    const text = element("span", "home-run-text");
    text.append(element("span", "home-run-name", run.workflow),
                element("span", "small muted", `${STATE_TEXT[run.state] ?? run.state} · ${dateText(run.started)}`));
    row.append(statusShape(SHAPE[run.state] ?? null), text, element("span"));
    return row;
  }));
}


// =============================================================================
// Loading
// =============================================================================

async function refresh() {
  let running = false;
  try {
    const runs = await fetchJson(inOrganization("api/workflow-runs", organization));
    if (!runId() && runs.length) history.replaceState(history.state, "", `#${encodeURIComponent(runs[0].id)}`);
    drawOthers(runs);
    if (runId()) {
      const run = await fetchJson(inOrganization(`api/workflow-run?run=${encodeURIComponent(runId())}`, organization));
      draw(run);
      running = run.state === "running";
    } else {
      setText(page.headline, "No workflow runs yet. Launch one from Launch.");
    }
    page.problem.hidden = true;
  } catch (error) {
    page.problem.hidden = false;
    setText(page.problem, `The workflow run could not be read: ${error.message}. Trying again.`);
  }
  return running;
}

async function poll() {
  const running = await refresh();
  setTimeout(poll, running ? POLL_MS : IDLE_MS);
}

async function start() {
  drawNavbar("launch");
  startPanels("workflow");
  drawBackdrops();
  organization = chosenOrganization((await readOrganizations()).organizations);
  page.cancel.addEventListener("click", async () => {
    page.cancel.disabled = true;
    const result = await send("api/workflow-runs/cancel", { org: organization, run: runId() });
    page.cancel.disabled = false;
    page.problem.hidden  = result.ok;
    if (!result.ok) sayProblem(page.problem, result.body, "It could not be cancelled.");
    else setText(page.cancel, "Cancelling…");
  });
  // Deleting asks once more on the button itself, then goes to the Runs page.
  page["delete-run"].addEventListener("click", async () => {
    if (!page["delete-run"].dataset.sure) {
      page["delete-run"].dataset.sure = "1";
      setText(page["delete-run"], "Delete this workflow run");
      return;
    }
    page["delete-run"].disabled = true;
    const result = await send("api/workflow-runs/delete", { org: organization, run: runId() });
    if (result.ok) {
      location.href = `runs.html${location.search}`;
      return;
    }
    page["delete-run"].disabled = false;
    page.problem.hidden = false;
    sayProblem(page.problem, result.body, "It could not be deleted.");
  });
  addEventListener("hashchange", () => {
    drawnKey = "";
    refresh();
  });
  poll();
}

start().catch((error) => setText(page.headline, error.message));
