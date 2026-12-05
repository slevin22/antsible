// A workflow run: its steps as a graph, each step's state, and its runs, kept current while it
// goes on. Choosing a step opens its run.

// =============================================================================
// Imports
// =============================================================================

import { drawBackdrops }                                         from "./backdrop.js";
import { confirmAction }                                         from "./confirm.js";
import { dataTable }                                             from "./datatable.js";
import { element, formatSeconds, setText, pageParts, linkTo, sayProblem }    from "./dom.js";
import { drawGraph }                                             from "./graph.js";
import { endedSteps, handedOnLines }                             from "./logic.js";
import { drawNavbar }                                            from "./navbar.js";
import { chosenOrganization, inOrganization, readOrganizations } from "./orgs.js";
import { startPanels }                                           from "./panels.js";
import { fetchJson, send }                                       from "./session.js";
import { bulkOutcome }                                           from "./removal.js";
import { statusShape }                                           from "./shapes.js";
import { dateText, plural, timeNode }                                              from "./format.js";


// =============================================================================
// Constants
// =============================================================================

const POLL_MS    = 1000;
const IDLE_MS    = 10000;
const STATE_TEXT = { running: "Running", succeeded: "Succeeded", failed: "Failed",
                     cancelled: "Cancelled", interrupted: "Interrupted" };
const SHAPE      = { running: "running", succeeded: "ok", failed: "failed", cancelled: "skipped",
                     "not needed": "skipped", skipped: "skipped", waiting: null, interrupted: "failed" };

const page = pageParts(["all-runs", "run-state", "elapsed", "workflow-name", "headline", "cancel", "delete-run", "watch", "again", "resume", "problem", "steps",
   "asked", "workflow-runs", "graph"]);

// How a run's state is grouped for the State buttons: a failed or interrupted run is Failed, one
// cancelled or succeeded is Finished, and anything waiting (for an approval, say) is Waiting.
const RUN_GROUPS = [["", "All"], ["running", "Running"], ["waiting", "Waiting"], ["finished", "Finished"], ["failed", "Failed"]];
const groupOf    = (state) => (state === "running" ? "running" : state.startsWith("waiting") ? "waiting"
  : ["failed", "interrupted"].includes(state) ? "failed" : "finished");

let organization = "";
let drawnKey     = "";
// What the steps list was last drawn from.
let stepsKey     = "";
// The run last drawn: what Resume asks for again.
let lastRun      = null;
// The table of every workflow run, and what it was last drawn from (a key of the rows).
let runsTable    = null;
let runsKey      = "";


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
  if (run.state === "running") return `${count("running")} running, ${endedSteps(states)} of ${states.length} done`;
  if (run.state === "succeeded") {
    const failed = count("failed");
    return failed ? `Succeeded: ${failed} failed step${failed === 1 ? " was" : "s were"} handled by later steps`
                  : "All needed steps succeeded";
  }
  if (run.state === "cancelled") return `Cancelled by ${run.cancelled_by}`;
  if (run.state === "interrupted") return "Antsible stopped while this ran";
  return `${plural(count("failed"), "step")} failed`;
}

// A step's run: an ordinary run's page, or, for a step that runs a workflow, that workflow run's.
function runAddress(run) {
  const page = run.startsWith("wf-") ? "workflow.html" : "run.html";
  return `${page}${inOrganization("", organization)}#${encodeURIComponent(run)}`;
}


// =============================================================================
// Drawing
// =============================================================================

// Approve or deny a waiting approval here, as on the Approvals page; denying asks for a reason.
async function answer(name, approve) {
  let reason = "";
  if (!approve) {
    const box = element("textarea", "field");
    box.rows = 3;
    box.placeholder = "Why (optional): shown on the step and kept in the activity log";
    const detail = element("div");
    detail.append(box);
    if (!await confirmAction(`Deny ${name}?`, detail, "Deny", "Keep waiting")) return;
    reason = box.value.trim();
  }
  const result = await send("api/approvals/decide", { org: organization, run: runId(), step: name, approve, reason });
  page.problem.hidden = result.ok;
  if (!result.ok) sayProblem(page.problem, result.body, "The answer was not taken.");
  else refresh();
}

function stepRow(name, step, asking = null) {
  const row  = element(step.run ? "a" : "div", "home-run file-row");
  if (step.run) row.href = runAddress(step.run);
  const text = element("span", "home-run-text");
  text.append(element("span", "home-run-name", name),
              element("span", "small muted", [step.state, step.message].filter(Boolean).join(" · ")),
              ...handedOnLines(step).map((line) => element("span", "small muted", line)));
  // A waiting approval this person may answer: answered here, without going to Approvals.
  if (asking?.may) {
    const buttons = element("span", "form-actions compact");
    const yes = element("button", "button-primary", "Approve");
    const no  = element("button", "button", "Deny");
    yes.type = no.type = "button";
    yes.addEventListener("click", () => answer(name, true));
    no.addEventListener("click", () => answer(name, false));
    buttons.append(yes, no);
    text.append(buttons);
  } else if (asking?.own) {
    text.append(element("span", "small muted", "You started this run, so someone else approves it."));
  }
  row.append(statusShape(SHAPE[step.state] ?? null), text,
             element("span", "small muted", step.started ? seconds(step.started, step.ended) : ""));
  return row;
}

function draw(run) {
  lastRun = run;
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
  const active = Object.values(run.steps).find((step) => step.state === "running" && step.run && !step.run.startsWith("wf-"));
  page.watch.hidden = !active;
  if (active) {
    const address = new URLSearchParams(inOrganization("", organization).slice(1));
    address.set("follow", "1");
    page.watch.href = `run.html?${address}#${encodeURIComponent(active.run)}`;
  }
  page.again.hidden  = run.state === "running";
  page.resume.hidden = !run.can_resume;
  page.again.href    = `launch.html${inOrganization("", organization)}#w:${run.project}/${run.workflow}`;
  // Drawn again only when a step changed: redrawn on every look, its buttons (Approve, Deny)
  // would be replaced under the pointer and a click lost.
  // A running step's time moves on every few seconds, unless there are buttons to keep still.
  const ticking  = Object.values(run.steps).some((step) => step.state === "running")
    && !Object.values(run.can_answer ?? {}).some((asked) => asked.may);
  const stepsNow = JSON.stringify([run.steps, run.can_answer]) + (ticking ? Math.floor(Date.now() / 5000) : "");
  if (stepsNow !== stepsKey) {
    stepsKey = stepsNow;
    page.steps.replaceChildren(...run.definition.steps.map((step) => stepRow(step.name, run.steps[step.name], run.can_answer?.[step.name])));
  }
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
  if (run.parent) addLink("Run by", link(`${run.parent} (step ${run.parent_step})`, `workflow.html${place}#${encodeURIComponent(run.parent)}`));
  if (run.resumed_from) addLink("Resumed from", link(run.resumed_from, `workflow.html${place}#${encodeURIComponent(run.resumed_from)}`));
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

// How long a run took, or has taken so far, in seconds (to sort by).
const tookSeconds = (run) => {
  const start = Date.parse(run.started);
  return Number.isNaN(start) ? 0 : Math.max(0, ((run.ended ? Date.parse(run.ended) : Date.now()) - start) / 1000);
};

function stateCell(run) {
  const cell = element("span", "run-status");
  cell.append(statusShape(SHAPE[run.state] ?? "ignored"), element("span", "small", STATE_TEXT[run.state] ?? run.state));
  return cell;
}

const RUN_COLUMNS = [
  { key: "workflow", label: "Workflow", fixed: true, value: (run) => run.workflow },
  { key: "project", label: "Project", value: (run) => run.project_name },
  { key: "state", label: "State", value: (run) => STATE_TEXT[run.state] ?? run.state, render: stateCell },
  { key: "started", label: "Started", value: (run) => run.started, searched: false, render: (run) => timeNode(run.started) },
  { key: "took", label: "Took", number: true, searched: false, sortValue: tookSeconds, value: (run) => seconds(run.started, run.ended) },
  { key: "who", label: "Started by", value: (run) => run.who, className: "small" },
];

// The rows carry no permission flags (only a single run's page does), so what the page already
// uses to show its own buttons decides which rows may be tried; the server refuses the rest.
const canCancel = (run) => run.state === "running";
const canDelete = (run) => !(run.state === "running" || run.state.startsWith("waiting"));

// The page's status line, said after a bulk action.
function report(text) {
  page.problem.hidden = false;
  setText(page.problem, text);
}

// A run named in a confirmation: its workflow and when it started.
function runList(rows) {
  const list = element("ul", "small removal-list");
  list.append(...rows.slice(0, 20).map((run) => element("li", "", `${run.workflow} · ${run.project_name} · started ${dateText(run.started)}`)));
  if (rows.length > 20) list.append(element("li", "muted", `and ${rows.length - 20} more`));
  return list;
}

// Several runs at once, one request each: how many went, and why the rest did not.
async function eachRun(rows, route) {
  const refused = [];
  let done = 0;
  for (const run of rows) {
    const result = await send(route, { org: organization, run: run.id });
    if (result.ok) done += 1;
    else refused.push(`${run.workflow}: ${result.body.error ?? "refused"}`);
  }
  return { done, refused };
}

async function reloadRuns() {
  runsKey  = "";
  drawnKey = "";
  await refresh();
}

async function cancelRuns(rows, skipped) {
  if (!await confirmAction(`Cancel ${plural(rows.length, "workflow run")}?`, runList(rows), `Cancel ${plural(rows.length, "run")}`, "Let them run")) return false;
  const { done, refused } = await eachRun(rows, "api/workflow-runs/cancel");
  await reloadRuns();
  report(bulkOutcome(`Cancelling ${plural(done, "workflow run")}.`, "workflow run",
                     [[skipped, "not running"], [refused.length, `refused (${refused.join("; ")})`]]));
  return true;
}

async function deleteRuns(rows, skipped) {
  const detail = element("div");
  detail.append(runList(rows), element("p", "small muted", "Their records are removed for good. This cannot be undone."));
  if (!await confirmAction(`Delete ${plural(rows.length, "workflow run")}?`, detail, `Delete ${plural(rows.length, "run")}`, "Keep them")) return false;
  const { done, refused } = await eachRun(rows, "api/workflow-runs/delete");
  // The run shown may be one that went: leave it, and the newest is shown instead.
  if (rows.some((run) => run.id === runId())) history.replaceState(history.state, "", location.pathname + location.search);
  await reloadRuns();
  report(bulkOutcome(`Deleted ${plural(done, "workflow run")}.`, "workflow run",
                     [[skipped, "still running or waiting"], [refused.length, `refused (${refused.join("; ")})`]]));
  return true;
}

// The table of every workflow run (the Runs page lists only playbook runs): the one run shown
// is marked, and choosing another sets the address, as a link did.
function drawRuns(runs) {
  if (!runsTable) {
    runsTable = dataTable(page["workflow-runs"], runs, {
      id: "workflow-runs", columns: RUN_COLUMNS, sort: "started", down: true, noun: "workflow run", search: "Find workflow runs",
      rowKey: (run) => run.id, pick: (run) => { location.hash = `#${encodeURIComponent(run.id)}`; },
      rowClass: (run) => (run.id === runId() ? "current-run" : ""),
      select: {
        label: (run) => `${run.workflow}, started ${dateText(run.started)}`,
        actions: [
          { text: "Cancel", title: "Cancel the ticked runs that are running", allowed: canCancel, run: cancelRuns },
          { text: "Delete", title: "Delete the ticked runs' records; this cannot be undone", danger: true, allowed: canDelete, run: deleteRuns },
        ],
      },
      filters: [
        { key: "state", label: "Show runs that are", kind: "toggles", options: () => RUN_GROUPS, match: (run, value) => groupOf(run.state) === value },
        { key: "workflow", label: "Workflow", options: (found) => [...new Set(found.map((run) => run.workflow))].sort().map((name) => [name, name]),
          match: (run, value) => run.workflow === value },
        { key: "project", label: "Project", options: (found) => [...new Set(found.map((run) => run.project_name))].sort().map((name) => [name, name]),
          match: (run, value) => run.project_name === value },
      ],
      empty: "No workflow runs yet. A workflow run is one go through a workflow's steps. Start one with Run on Launch.", howTo: "workflows",
      noMatch: "No workflow run matches these filters.",
    });
    return;
  }
  runsTable.draw(runs);
}


// =============================================================================
// Loading
// =============================================================================

async function refresh() {
  let running = false;
  try {
    const runs = await fetchJson(inOrganization("api/workflow-runs", organization));
    if (!runId() && runs.length) history.replaceState(history.state, "", `#${encodeURIComponent(runs[0].id)}`);
    // Drawn again when something changed, and every few seconds while one goes on (for its time).
    const key = JSON.stringify(runs) + (runs.some((item) => item.state === "running") ? Math.floor(Date.now() / 5000) : "");
    if (key !== runsKey) {
      runsKey  = key;
      drawRuns(runs);
    }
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
  // Resuming keeps what went well; the run's passwords were never kept, so they are asked again.
  page.resume.addEventListener("click", async () => {
    const run   = lastRun;
    const boxes = new Map();
    const detail = element("div");
    detail.append(element("p", "small muted", "The steps that went well are kept, with their runs, approvals and handed-on values; the rest run again with the same answers."));
    for (const name of run?.asks_again ?? []) {
      const box = element("input", "field");
      box.type = "password";
      box.autocomplete = "off";
      const label = element("label", "form-field");
      label.append(element("span", "name", name), box);
      detail.append(label);
      boxes.set(name, box);
    }
    if (!await confirmAction("Resume this workflow run?", detail, "Resume", "Cancel", false)) return;
    page.resume.disabled = true;
    const answers = Object.fromEntries([...boxes].map(([name, box]) => [name, box.value]));
    const result  = await send("api/workflow-runs/resume", { org: organization, run: runId(), answers });
    page.resume.disabled = false;
    page.problem.hidden  = result.ok;
    if (!result.ok) sayProblem(page.problem, result.body, "It could not be resumed.");
    else location.hash = encodeURIComponent(result.body.run);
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
  drawRuns(null);
  addEventListener("hashchange", () => {
    drawnKey = "";
    stepsKey = "";
    runsKey  = "";
    refresh();
  });
  poll();
}

start().catch((error) => setText(page.headline, error.message));
