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
const TEN              = 10;
// A workflow step's states that mean it is over, and how much of a handed-on value to show.
const ENDED_STEPS      = new Set(["succeeded", "failed", "skipped", "not needed", "cancelled", "interrupted"]);
const STAT_CHARS       = 40;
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

// How long a host must have had nothing new to do before it counts as finished: between two
// tasks the next one starts at once, so a shorter pause is only the gap between them.
const SETTLE_SECONDS = 3;
const INDEPENDENT    = ["free", "host_pinned"];

// Whether a host has a finished result for every task its play has shown so far.
function finishedKnownTasks(hostCells, play) {
  if (!play?.order?.length) return false;
  const finished = new Set(hostCells.filter((cell) => cell.play === play.id && cell.ended !== null)
    .map((cell) => cell.task));
  return play.order.every((task) => finished.has(task));
}

// What a host is doing at this moment: {state, cell}. ``context`` ({play, now, cellsOfHost}),
// when given, lets a host that has finished all the tasks its play has shown, with nothing new
// for a few seconds, count as done before the run ends: a host of a free play goes through the
// tasks by itself; those of a linear play are done when every host that has not stopped is.
export function hostActivity(hostCells, run, context = null) {
  const base = baseActivity(hostCells, run);
  if (base.state !== "waiting" || run.outcome !== "running" || !context?.play) return base;
  const { play, now, cellsOfHost } = context;
  if (!finishedKnownTasks(hostCells, play)) return base;
  const ended = Math.max(...hostCells.filter((cell) => cell.play === play.id).map((cell) => cell.ended ?? 0));
  if (now - ended < SETTLE_SECONDS) return base;
  const alone = INDEPENDENT.includes(play.strategy);
  const blocked = !alone && play.hosts.some((host) => {
    const others = cellsOfHost(host);
    const seen = baseActivity(others, run).state;
    return seen === "running" || (seen !== "stopped" && !finishedKnownTasks(others, play));
  });
  return blocked ? base : { state: "done", cell: null };
}

function baseActivity(hostCells, run) {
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

// How the task map is drawn: a slim strip beside the log, a wide map above it, or bars.
export function mapKind(hostCount, wideWidth, { slimHosts, nameWidth, boxWidth, gapWidth }) {
  if (hostCount <= slimHosts) return "slim";
  const needed = nameWidth + hostCount * boxWidth + Math.floor(hostCount / TEN) * gapWidth;
  return needed <= wideWidth ? "wide" : "bars";
}

// Where the task map goes and how it is drawn. ``choice`` is the person's: "top" or "side" keep
// it there; "auto" puts it at the side while the log keeps room beside it (``room`` is the width
// beside the summary), and always for a few hosts. Either way it is a box per host for each task
// (a column per host for a few hosts), as on top; only on top, when even the whole width cannot
// hold a box per host, a bar per task. At the side with more than a few hosts, ``width`` is how
// wide the map needs to be for its boxes (sideName holds the task names there).
export function mapLayout(hostCount, room, choice, sizes) {
  const slim   = hostCount <= sizes.slimHosts;
  const boxes  = hostCount * sizes.boxWidth + Math.floor(hostCount / TEN) * sizes.gapWidth;
  const width  = Math.max(sizes.sideWidth, (sizes.sideName ?? sizes.nameWidth) + boxes);
  const sideFits = slim || room - width >= sizes.logMin;
  const place  = choice === "top" || choice === "side" ? choice : sideFits ? "side" : "top";
  if (place === "side") return slim ? { place, kind: "slim" } : { place, kind: "wide", width };
  const kind = mapKind(hostCount, room, sizes);
  return { place, kind: kind === "slim" ? "wide" : kind };
}

// Host names without the domain they all share, which would otherwise fill every label.
export function shortHosts(hosts) {
  const parts  = hosts.map((host) => host.split("."));
  let   shared = 0;
  while (hosts.length > 1 && parts.every((part) => part.length - shared > 1
    && part.at(-1 - shared) === parts[0].at(-1 - shared))) shared += 1;
  return new Map(hosts.map((host, index) => [host, parts[index].slice(0, parts[index].length - shared).join(".")]));
}

// A result's line in three parts, so that the host, which people scan for, can stand out. The
// parts always join up to the line exactly as it was.
export function splitLine(text) {
  const match = /^([^[\]{}]*)(\[[^\]]+\])/.exec(text);
  return match ? { lead: match[1], host: match[2], rest: text.slice(match[0].length) }
    : { lead: "", host: "", rest: text };
}

// A heading as its kind and its name, such as "Handler" and "Restart service".
export function splitHeading(text) {
  const match = /^(TASK|RUNNING HANDLER|PLAY) \[(.*)\]$/s.exec(text);
  if (!match) return { kind: "", name: text };
  return { kind: { TASK: "", "RUNNING HANDLER": "Handler", PLAY: "Play" }[match[1]], name: match[2] };
}

// How many results of each status a list holds.
export function countStatuses(cells, outcome) {
  const counts = Object.fromEntries(STATUSES.map((status) => [status, 0]));
  for (const cell of cells) counts[shownStatus(cell, outcome)] += 1;
  return counts;
}

// Where a host is along the tasks seen so far. More tasks may still appear.
export function hostProgress(hostCells, order) {
  const places   = new Map(order.map((id, index) => [id, index]));
  const reached  = hostCells.filter((cell) => places.has(cell.task)).sort(byStart).at(-1);
  return { done: reached ? places.get(reached.task) + 1 : 0, total: order.length };
}

// Hosts gathered by where they are, for the marker bar.
export function markers(hosts) {
  const groups = new Map();
  for (const host of hosts) {
    const key = `${host.done} ${host.state}`;
    if (!groups.has(key)) groups.set(key, { key, done: host.done, state: host.state, hosts: [] });
    groups.get(key).hosts.push(host.name);
  }
  return [...groups.values()].sort((a, b) => a.done - b.done);
}

// The parts of the half ring, leaving out empty ones.
export function ringParts(activities) {
  return ["running", "waiting", "done", "stopped"]
    .map((state) => ({ state, count: activities.filter((item) => item.state === state).length }))
    .filter((part) => part.count > 0);
}

// The sentence at the top, with the result it is about when there is one.
export function headline(run, attention, hostCount) {
  const stopped = attention.filter(({ kind }) => kind === "failed" || kind === "unreachable");
  const hosts   = new Set(stopped.map(({ cell }) => cell.host)).size;
  if (hosts) {
    const text = hostCount === hosts && hosts > 1 ? "Every host stopped"
      : `${hosts === 1 ? "One host" : `${hosts} hosts`} stopped`;
    return { text, cell: stopped[0].cell };
  }
  if (run.outcome === "interrupted") return { text: "Run interrupted", cell: attention[0]?.cell ?? null };

  const slow = attention.find(({ kind }) => kind === "slow");
  if (slow)                          return { text: "One task is slow", cell: slow.cell };
  return { text: run.outcome === "running" ? "Running well" : "Finished, no failures", cell: null };
}

// A task that appears during a run starts the way most tasks already in view are, folded when
// they are evenly split. The first tasks of a run follow the last Collapse all or Expand all.
export function startsFolded(foldedCount, openCount, prefersFolded = false) {
  if (foldedCount + openCount === 0) return prefersFolded;
  return foldedCount >= openCount;
}

// One ant for each host that is running a task, in inventory order, up to ``max``. Ants on the
// same task stand in a row, so each gets a slot counted from the end of that task's line.
export function antPlaces(cells, hostOrder, max) {
  const order   = new Map(hostOrder.map((host, index) => [host, index]));
  const running = cells.filter((cell) => cell.status === "running")
                       .sort((a, b) => (order.get(a.host) ?? Infinity) - (order.get(b.host) ?? Infinity))
                       .slice(0, max);
  const slots   = new Map();
  return running.map(({ host, task }) => {
    const slot = slots.get(task) ?? 0;
    slots.set(task, slot + 1);
    return { host, task, slot };
  });
}

// A task's progress bar: how many of its hosts are done, split by outcome in a fixed order so
// that bars of different tasks compare at a glance. Hosts not yet started count as left.
const PROGRESS_ORDER = ["ok", "changed", "ignored", "skipped", "failed", "unreachable", "interrupted"];

export function taskProgress(cells, hostCount) {
  const counts = new Map();
  for (const cell of cells) {
    if (cell.status !== "running") counts.set(cell.status, (counts.get(cell.status) ?? 0) + 1);
  }
  const parts = PROGRESS_ORDER.filter((status) => counts.has(status))
                              .map((status) => ({ status, count: counts.get(status) }));
  const done  = parts.reduce((sum, part) => sum + part.count, 0);
  return { done, total: Math.max(hostCount, cells.length), parts };
}

// The tasks that took longest on any host, longest first.
export function longestTasks(tasks, cellsOfTask, now, count) {
  return tasks
    .map((task) => ({ task, seconds: longest(cellsOfTask(task.id), now) }))
    .filter((item) => item.seconds > 0)
    .sort((a, b) => b.seconds - a.seconds)
    .slice(0, count);
}

export function longest(cells, now) {
  return Math.max(0, ...cells.filter((cell) => cell.status !== "skipped")
    .map((cell) => (cell.ended ?? now) - cell.started));
}


// How many of a workflow's steps are over, however they ended (not only the ones that went well).
export function endedSteps(states) {
  return states.filter((state) => ENDED_STEPS.has(state)).length;
}

// What a workflow step handed on (``stats``) and held back (``stats_withheld``), as the two lines
// shown in its details; records from before these fields have neither, and say nothing.
export function handedOnLines(step) {
  const shown = (value) => {
    const text = typeof value === "string" ? value : JSON.stringify(value) ?? String(value);
    return text.length > STAT_CHARS ? `${text.slice(0, STAT_CHARS - 1)}…` : text;
  };
  const lines = [];
  const stats = Object.entries(step?.stats ?? {});
  if (stats.length) lines.push(`Handed on: ${stats.map(([name, value]) => `${name} = ${shown(value)}`).join(", ")}`);
  const withheld = step?.stats_withheld ?? [];
  if (withheld.length) lines.push(`Not handed on: ${withheld.join(", ")}`);
  // What earlier steps handed on that this one was not given (its template is locked, say).
  const missed = step?.not_received ?? [];
  if (missed.length) lines.push(`Not given ${missed.join(", ")}: ${step.not_received_why || "not taken"}`);
  return lines;
}
