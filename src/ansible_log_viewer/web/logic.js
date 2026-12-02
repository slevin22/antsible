// Decisions about what a run's state means. Nothing here touches the page.

// =============================================================================
// Constants
// =============================================================================

export const STATUSES = ["running", "ok", "changed", "failed", "unreachable", "skipped",
                         "ignored", "interrupted"];

export const MARKS = { running: "", ok: "✓", changed: "~", failed: "✗", unreachable: "!",
                       skipped: "–", ignored: "i", interrupted: "×" };

const QUIET            = new Set(["ok", "changed", "skipped"]);
const DECIDING_SECONDS = 2;
const SLOW_SECONDS     = 30;
const SLOW_MULTIPLE    = 3;
const ATTENTION_RANK   = { unreachable: 0, failed: 0, interrupted: 0, slow: 1, continued: 2,
                           ignored: 3 };


// =============================================================================
// Helpers
// =============================================================================

export function median(values) {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b);
  return sorted[Math.floor(sorted.length / 2)];
}

function byStart(a, b) {
  return a.started - b.started;
}


// =============================================================================
// Core logic
// =============================================================================

// A run that stopped leaves its unfinished results marked running.
export function shownStatus(cell, outcome) {
  return cell.status === "running" && outcome !== "running" ? "interrupted" : cell.status;
}

// Whether a host went on to other tasks after failing, as it does when a rescue section
// handles the failure. An always section looks the same until the final totals arrive, and
// those say whether the host's last failure counted.
export function hostContinued(cell, hostCells, totals) {
  const later = hostCells.filter((other) => other.play === cell.play && other.started > cell.started);
  if (!later.length) return false;

  const lastFailure = !later.some((other) => other.status === "failed");
  return !(lastFailure && totals?.[cell.host]?.failures > 0);
}

// Whether a running result has taken far longer than the same task did on other hosts.
export function isSlow(cell, taskCells, now) {
  if (cell.status !== "running") return false;
  const typical = median(taskCells.filter((other) => other.ended).map((other) => other.ended - other.started));
  const elapsed = now - cell.started;
  return typical !== null && elapsed > SLOW_SECONDS && elapsed > typical * SLOW_MULTIPLE;
}

function attentionKind(cell, context) {
  const status = shownStatus(cell, context.run.outcome);
  if (status === "failed") {
    const continued = hostContinued(cell, context.cellsOfHost(cell.host), context.run.totals);
    return continued ? "continued" : "failed";
  }
  if (["unreachable", "ignored", "interrupted"].includes(status)) return status;
  return isSlow(cell, context.cellsOfTask(cell.task), context.now) ? "slow" : null;
}

// Results worth a person's attention: real problems first, handled ones last, each in the
// order they happened.
export function attentionItems(cells, context) {
  return cells
    .map((cell) => ({ cell, kind: attentionKind(cell, context) }))
    .filter((item) => item.kind)
    .sort((a, b) => ATTENTION_RANK[a.kind] - ATTENTION_RANK[b.kind] || byStart(a.cell, b.cell));
}

// What a host is doing at this moment: {state, cell}.
export function hostActivity(hostCells, run) {
  const last = [...hostCells].sort(byStart).at(-1);
  if (!last) return { state: run.outcome === "running" ? "waiting" : "done", cell: null };

  const status = shownStatus(last, run.outcome);
  if (status === "running")                           return { state: "running", cell: last };
  if (["unreachable", "interrupted"].includes(status)) return { state: "stopped", cell: last };
  if (status === "failed" && !(run.totals?.[last.host]?.failures === 0)) {
    return { state: "stopped", cell: last };
  }
  return { state: run.outcome === "running" ? "waiting" : "done", cell: null };
}

// The most recent result that printed something. Skipping and silent tasks leave the
// previous output in place.
export function latestOutput(cells) {
  return cells.filter((cell) => cell.latest)
    .reduce((newest, cell) => (!newest || cell.latestAt >= newest.latestAt ? cell : newest), null);
}

// Gather hosts doing the same thing, for runs with too many hosts to list.
export function groupActivities(activities) {
  const groups = new Map();
  for (const activity of activities) {
    const key = activity.state === "running" ? activity.cell.task : activity.state;
    if (!groups.has(key)) groups.set(key, { key, state: activity.state, hosts: [], oldest: null });
    const group = groups.get(key);
    group.hosts.push(activity.host);
    if (activity.state === "running") {
      group.oldest = Math.min(group.oldest ?? Infinity, activity.cell.started);
    }
  }
  return [...groups.values()];
}

// Whether a task has nothing left to show: every host that will reach it finished quietly.
export function isQuiet(cells, hostCount, outcome) {
  const finished = cells.length >= hostCount || outcome !== "running";
  return finished && cells.length > 0 && cells.every((cell) => QUIET.has(cell.status));
}

// Whether no host has done anything but skip a task. Deciding to skip takes a moment, during
// which a host counts as running, so a host must run for a while to count as not skipping.
export function isSkippedEverywhere(cells, now) {
  return cells.length > 0 && cells.every((cell) => cell.status === "skipped"
    || (cell.status === "running" && now - cell.started < DECIDING_SECONDS));
}

// Whether every result so far is a finished skip.
export function hasOnlySkips(cells) {
  return cells.length > 0 && cells.every((cell) => cell.status === "skipped");
}

// How many per-host slots fit beside the task names; more hosts than this get a bar.
export function slotCapacity(width, { slotWidth, nameWidth, maximum }) {
  const reserved = Math.min(nameWidth, width * 0.5);
  return Math.max(0, Math.min(maximum, Math.floor((width - reserved) / slotWidth)));
}
