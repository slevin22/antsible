// The Runs page: every run in the organization, newest first, in the table engine: found by
// playbook and more, by state and project, with columns to choose (who launched it, template,
// inventory, the hosts it reached). Each row opens its run; runs waiting for a slot are above.

// =============================================================================
// Imports
// =============================================================================

import { actionRow, rowButton }                              from "./actionrow.js";
import { drawBackdrops }                                     from "./backdrop.js";
import { confirmAction }                                     from "./confirm.js";
import { bulkOutcome }                                       from "./removal.js";
import { dataTable }                                         from "./datatable.js";
import { element, formatSeconds, linkTo, pageParts, setText, sayProblem, closeOnOutside } from "./dom.js";
import { plural, dateText, timeNode }                                  from "./format.js";
import { RUN_STATES, ago, dayOf, outcomeOf }                 from "./homeview.js";
import { drawNavbar }                                        from "./navbar.js";
import { chosenOrganization, inOrganization, readOrganizations } from "./orgs.js";
import { startPanels }                                       from "./panels.js";
import { goToLogin, send }                                   from "./session.js";
import { statusShape }                                       from "./shapes.js";


// =============================================================================
// Constants
// =============================================================================

const REFRESH_MS = 5000;

const page = pageParts(["day-chip", "count", "runs", "clear", "queue-section", "queue-why", "queue"]);

let organization = "";
let runs         = [];
let table        = null;
// From Home's history: one project and one local day, until cleared.
let onlyDay      = "";
let startProject = "";
let startTemplate = "";
// Runs this page asked to cancel, so their buttons stay "Cancelling…" until they end.
const cancelling = new Set();


// =============================================================================
// Drawing
// =============================================================================

const runAddress = (run) => `run.html${inOrganization("", organization)}#${encodeURIComponent(run.id)}`;

// The hosts a run reached, in a small pop-up: each with its result, linked to its page.
function hostsButton(run) {
  const holder = element("span", "runs-hosts");
  const hosts  = Object.entries(run.hosts ?? {});
  const open   = element("button", "button small-button", hosts.length ? plural(hosts.length, "host") : "No hosts");
  open.type    = "button";
  open.disabled = !hosts.length;
  open.title   = hosts.length ? `The hosts ${run.playbook} reached, with each one's result` : "No totals yet";
  open.setAttribute("aria-expanded", "false");
  const list = element("div", "runs-hosts-list");
  list.hidden = true;
  const show = (on) => {
    list.hidden = !on;
    open.setAttribute("aria-expanded", String(on));
    if (on && !list.childElementCount) {
      list.append(...hosts.sort(([a], [b]) => a.localeCompare(b)).map(([host, result]) => {
        const line = linkTo(host, `host.html${inOrganization("", organization)}#${encodeURIComponent(host)}`, `${host}: ${result}; open its page`);
        line.className = "runs-host";
        line.prepend(statusShape(result));
        line.append(element("span", "small muted", result));
        return line;
      }));
    }
  };
  open.addEventListener("click", (event) => {
    event.stopPropagation();
    show(list.hidden);
  });
  closeOnOutside(holder, () => show(false));
  holder.append(open, list);
  return holder;
}


function statusCell(run) {
  const running = run.outcome === "running";
  const { status, text } = running ? { status: "running", text: "Running" } : outcomeOf(run);
  const cell = element("span", "run-status");
  cell.append(statusShape(status), element("span", "small", text));
  return cell;
}

function nameCell(run) {
  const cell = element("span", "home-run-text");
  const link = linkTo(run.playbook, runAddress(run), dateText(run.started, "exact"));
  link.className = "home-run-name";
  const place = run.project_name ?? run.project ?? (run.read_inventory ? `Inventory ${run.inventory_name ?? run.read_inventory}` : null);
  cell.append(link, element("span", "small muted", place ?? (run.organization === null ? "No organization" : "")));
  return cell;
}

// Each run's buttons: Cancel while it runs, and Relaunch.
function runActions(run) {
  const found = [];
  if (run.can_cancel) {
    const cancel = rowButton(cancelling.has(run.id) ? "Cancelling…" : "Cancel", `Cancel ${run.playbook}`);
    cancel.disabled = cancelling.has(run.id);
    cancel.addEventListener("click", async () => {
      cancel.disabled = true;
      const result = await send("api/runs/cancel", { org: organization, run: run.id });
      if (result.ok) cancelling.add(run.id);
      setText(cancel, result.ok ? "Cancelling…" : "Could not cancel");
      cancel.title = result.ok ? "" : result.body.error ?? "";
    });
    found.push(cancel);
  }
  if (run.can_again) found.push(relaunchLink(run));
  if (run.can_again && countOf(run, FAILED_RESULTS)) found.push(relaunchFailedButton(run));
  return found;
}

// Relaunch is Edit and relaunch: Launch with the form filled in from this run, to change first.
function relaunchLink(run) {
  const link = element("a", "button", "Relaunch");
  link.href  = `launch.html${inOrganization(`?from=${encodeURIComponent(run.id)}`, organization)}`
    + `#${encodeURIComponent(run.project)}/${encodeURIComponent(run.template_slug)}`;
  link.title = `Open ${run.template ?? run.playbook} on Launch with this run's values filled in, to change them first`;
  return link;
}

// Relaunch failed: the same run again at once, on only the hosts that failed or were unreachable.
function relaunchFailedButton(run) {
  const failed = Object.entries(run.hosts ?? {}).filter(([, result]) => FAILED_RESULTS.has(result)).map(([host]) => host).sort();
  const button = rowButton("Relaunch failed", `Run ${run.template ?? run.playbook} again on only ${failed.join(", ")}`);
  button.addEventListener("click", async () => {
    const sure = await confirmAction(`Relaunch ${run.template ?? run.playbook} on ${plural(failed.length, "host")}?`,
      `It runs again with the same values, on only the hosts that failed or could not be reached: ${failed.join(", ")}.`, "Relaunch", "Cancel", false);
    if (!sure) return;
    button.disabled = true;
    const result = await send("api/runs/again", { org: organization, run: run.id, failed: true });
    if (result.ok) {
      location.href = runAddress({ ...run, id: result.body.run });
      return;
    }
    button.disabled = false;
    report(result.body.error ?? "It could not be relaunched.");
  });
  return button;
}

// How many of a run's hosts went well (ok or changed) and how many did not (failed or unreachable),
// from the result recorded for each host.
const OK_RESULTS     = new Set(["ok", "changed"]);
const FAILED_RESULTS = new Set(["failed", "unreachable"]);
const countOf = (run, results) => Object.values(run.hosts ?? {}).filter((result) => results.has(result)).length;

// Template, Hosts, ok and failed counts and who launched it are shown by default; the choice of
// columns a person kept (the table engine's own) still decides what they see.
const COLUMNS = [
  { key: "status", label: "Result", value: (run) => (run.outcome === "running" ? "Running" : outcomeOf(run).text), render: statusCell },
  { key: "run", label: "Run", fixed: true, value: (run) => [run.playbook, run.project_name ?? run.project ?? run.inventory_name ?? ""], render: nameCell },
  { key: "template", label: "Template", value: (run) => run.template ?? "", className: "small" },
  { key: "inventory", label: "Inventory", shown: false, value: (run) => run.inventory ?? "", className: "small" },
  { key: "launched_by", label: "Launched by", value: (run) => run.launched_by ?? "by hand", className: "small" },
  { key: "hosts", label: "Hosts", number: true, value: (run) => Object.keys(run.hosts ?? {}), sortValue: (run) => Object.keys(run.hosts ?? {}).length, render: hostsButton },
  { key: "ok", label: "OK", number: true, searched: false, value: (run) => countOf(run, OK_RESULTS) },
  { key: "failed", label: "Failed", number: true, searched: false, value: (run) => countOf(run, FAILED_RESULTS) },
  { key: "started", label: "Started", value: (run) => run.started, searched: false,
    render: (run) => Object.assign(timeNode(run.started, { text: ago(Date.now() / 1000 - run.started) }), { className: "small muted" }) },
  { key: "took", label: "Took", number: true, searched: false, sortValue: (run) => (run.ended ?? Date.now() / 1000) - run.started,
    value: (run) => (run.ended ? formatSeconds(run.ended - run.started) : run.outcome === "running" ? formatSeconds(Date.now() / 1000 - run.started) : ""),
    className: "small muted" },
];

function drawDayChip() {
  page["day-chip"].hidden = !onlyDay;
  if (!onlyDay) return;
  const label = new Date(`${onlyDay}T12:00`).toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" });
  const clear = element("button", "chip", `Only ${label} ×`);
  clear.type = "button";
  clear.title = "Show every day again";
  clear.addEventListener("click", () => {
    onlyDay = "";
    history.replaceState(history.state, "", location.pathname + location.search);
    draw();
  });
  page["day-chip"].replaceChildren(clear);
}

function drawActions() {
  page.clear.hidden = !runs.some((run) => run.can_delete);
}

// The page's status line, kept in view a while after a bulk action.
let reportedAt = 0;
function report(text) {
  reportedAt = Date.now();
  page.count.hidden = false;
  setText(page.count, text);
}

// A run named in a confirmation: its playbook and when it started.
const runItem = (run) => element("li", "", `${run.template ?? run.playbook} · ${ago(Date.now() / 1000 - run.started)}`);

function runList(rows) {
  const list = element("ul", "small removal-list");
  list.append(...rows.slice(0, 20).map(runItem));
  if (rows.length > 20) list.append(element("li", "muted", `and ${rows.length - 20} more`));
  return list;
}

async function deleteRuns(rows, skipped) {
  const detail = element("div");
  detail.append(runList(rows), element("p", "small muted", "Their logs and records are removed for good. This cannot be undone."));
  if (!await confirmAction(`Delete ${plural(rows.length, "run")}?`, detail, `Delete ${plural(rows.length, "run")}`, "Keep them")) return false;
  const result = await send("api/runs/delete", { org: organization, runs: rows.map((run) => run.id) });
  report(bulkOutcome(result.ok ? `Deleted ${plural(result.body.deleted, "run")}.` : result.body.error ?? "They could not be deleted.", "run",
                     [[skipped, "running, or not yours to delete"]]));
  await refresh(false);
  return result.ok;
}

// Several runs at once, one request each: what went and why the rest did not.
async function eachRun(rows, ask) {
  const refused = [];
  let done = 0;
  for (const run of rows) {
    const result = await ask(run);
    if (result.ok) done += 1;
    else refused.push(`${run.template ?? run.playbook}: ${result.body.error ?? "refused"}`);
  }
  return { done, refused };
}

async function cancelRuns(rows, skipped) {
  if (!await confirmAction(`Cancel ${plural(rows.length, "run")}?`, runList(rows), `Cancel ${plural(rows.length, "run")}`, "Let them run")) return false;
  const { done, refused } = await eachRun(rows, (run) => send("api/runs/cancel", { org: organization, run: run.id }).then((result) => {
    if (result.ok) cancelling.add(run.id);
    return result;
  }));
  report(bulkOutcome(`Cancelling ${plural(done, "run")}.`, "run", [[skipped, "not running, or not yours to cancel"], [refused.length, `refused (${refused.join("; ")})`]]));
  await refresh(false);
  return true;
}

// Run again: each with exactly what it was given; a run given a password is refused by the
// server (a password is never kept), and said so.
async function runAgain(rows, skipped) {
  const detail = element("div");
  detail.append(runList(rows), element("p", "small muted", "Each runs again with the values it was given. A run that was given a password is left out: launch it from Launch."));
  if (!await confirmAction(`Run ${plural(rows.length, "run")} again?`, detail, `Run ${rows.length === 1 ? "it" : "them"} again`, "Cancel", false)) return false;
  const { done, refused } = await eachRun(rows, (run) => send("api/runs/again", { org: organization, run: run.id }));
  report(bulkOutcome(`Started ${plural(done, "run")}.`, "run", [[skipped, "not templates' runs you may launch"], [refused.length, `refused (${refused.join("; ")})`]]));
  await refresh(false);
  return true;
}

async function clearHistory() {
  const count = runs.filter((run) => run.can_delete).length;
  const sure  = await confirmAction("Clear the run history?",
    `All ${count} finished run${count === 1 ? "" : "s"} you may delete in this organization go, with their logs. Running runs stay. This cannot be undone.`,
    "Clear history");
  if (!sure) return;
  const result = await send("api/runs/clear", { org: organization });
  report(result.ok ? `Deleted ${plural(result.body.deleted, "run")}.` : result.body.error ?? "The history could not be cleared.");
  await refresh(false);
}

function draw() {
  drawDayChip();
  drawActions();
  const shown = onlyDay ? runs.filter((run) => dayOf(run.started) === onlyDay) : runs;
  if (table) {
    table.draw(shown);
    return;
  }
  table = dataTable(page.runs, shown, {
    id: "runs", columns: COLUMNS, sort: "started", down: true, noun: "run",
    search: "Find runs by playbook, project, template…", rowKey: (run) => run.id,
    pick: (run) => { location.href = runAddress(run); }, actions: runActions,
    rowClass: (run) => (run.outcome === "running" ? "running" : ""),
    filters: [
      { key: "state", label: "Show runs that are", kind: "toggles", value: "all",
        options: () => RUN_STATES.map(([name, label]) => [name, label]),
        match: (run, value) => (RUN_STATES.find(([name]) => name === value) ?? RUN_STATES[0])[2](run) },
      { key: "project", label: "Project", value: startProject, all: "Every project",
        options: (found) => [...new Map(found.filter((run) => run.project).map((run) => [run.project, run.project_name ?? run.project]))]
          .sort(([, a], [, b]) => a.localeCompare(b)),
        match: (run, value) => run.project === value },
      { key: "template", label: "Template", value: startTemplate, all: "Every template",
        options: (found) => [...new Map(found.filter((run) => run.template_slug)
          .map((run) => [`${run.project}/${run.template_slug}`, run.template]))].sort(([, a], [, b]) => a.localeCompare(b)),
        match: (run, value) => `${run.project}/${run.template_slug}` === value },
    ],
    tools: [page.clear],
    select: {
      label: (run) => `${run.template ?? run.playbook}, started ${ago(Date.now() / 1000 - run.started)}`,
      actions: [
        { text: "Run again", title: "Run each ticked run again with the values it was given", allowed: (run) => run.can_again, run: runAgain },
        { text: "Cancel", title: "Cancel the ticked runs that are running", allowed: (run) => run.can_cancel && !cancelling.has(run.id), run: cancelRuns },
        { text: "Delete", title: "Delete the ticked runs' records and logs; this cannot be undone", danger: true,
          allowed: (run) => run.can_delete, run: deleteRuns },
      ],
    },
    empty: "No runs yet.", howTo: "templates/launching", noMatch: "No runs match these filters.",
  });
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
        if (!result.ok) sayProblem(page.count, result.body);
        await drawQueue();
      });
      actions.push(next);
    }
    if (item.can_cancel) {
      const cancel = rowButton("Cancel", "Take it out of the line; it never starts");
      cancel.addEventListener("click", async () => {
        const result = await send("api/runs/cancel", { org: organization, run: item.run });
        if (!result.ok) sayProblem(page.count, result.body);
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


async function refresh(again = true) {
  drawQueue().catch(() => {});
  try {
    const response = await fetch(inOrganization("api/runs", organization));
    if (response.status === 401) goToLogin();
    if (!response.ok) throw new Error(String(response.status));
    runs = await response.json();
    page.count.hidden = Date.now() - reportedAt > 30000;
    draw();
  } catch (error) {
    page.count.hidden = false;
    setText(page.count, `Cannot reach Antsible: ${error.message}. Trying again.`);
  }
  if (again) setTimeout(refresh, REFRESH_MS);
}

async function start() {
  drawNavbar("runs");
  startPanels("runs");
  page.clear.addEventListener("click", clearHistory);
  drawBackdrops();
  const { organizations } = await readOrganizations();
  organization = chosenOrganization(organizations);
  // Opened from Home's history: #project=…&day=YYYY-MM-DD.
  const asked = new URLSearchParams(location.hash.slice(1));
  if (/^\d{4}-\d{2}-\d{2}$/.test(asked.get("day") ?? "")) onlyDay = asked.get("day");
  startProject = asked.get("project") ?? "";
  startTemplate = asked.get("template") ?? "";
  refresh();
}

start();
