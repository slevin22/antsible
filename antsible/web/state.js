// The page's copy of a run, and what the viewer has chosen to look at.

// =============================================================================
// Imports
// =============================================================================

import { matcher } from "./search.js";
import { hasOnlySkips, isSkippedEverywhere, startsFolded } from "./logic.js";


// =============================================================================
// State
// =============================================================================

export const state = {
  runId       : null,
  // The template of a run just launched, shown while it gets ready (app.js launchWait).
  waitingFor  : null,
  run         : {},
  version     : 0,
  clockOffset : 0,
  plays       : new Map(),
  tasks       : new Map(),
  cells       : new Map(),
  cellsByTask : new Map(),
  cellsByHost : new Map(),

  log      : { order: "playbook", version: 0, sequence: [], groups: new Map() },

  filters  : { host: "", text: "", statuses: new Set(), matches: null, showSkipped: false },
  shut     : new Set(),
  selected : null,
  soloHost : null,
  tab      : "log",

  // How the first tasks of a run start, from the last Collapse all or Expand all.
  prefersFolded: false,

  // While a finished run is replaying, how many times faster than real time; otherwise 0.
  replaySpeed: 0,
  result   : false,
};


// =============================================================================
// Helpers
// =============================================================================

function addTo(index, key, cell) {
  if (!index.has(key)) index.set(key, new Map());
  index.get(key).set(cell.id, cell);
}

function valuesOf(index, key) {
  return [...(index.get(key)?.values() ?? [])];
}


// =============================================================================
// Reading
// =============================================================================

export const cellsOfTask = (taskId) => valuesOf(state.cellsByTask, taskId);
export const cellsOfHost = (host)   => valuesOf(state.cellsByHost, host);

export function cellAt(taskId, host) {
  return cellsOfTask(taskId).find((cell) => cell.host === host);
}

export function currentPlay() {
  return [...state.plays.values()].at(-1);
}

export function serverNow() {
  return Date.now() / 1000 + state.clockOffset;
}

export function runPath(suffix) {
  return `api/runs/${encodeURIComponent(state.runId)}/${suffix}`;
}

export function taskName(cell) {
  return state.tasks.get(cell?.task)?.name ?? "";
}

export function hostMatches(host) {
  return matcher(state.filters.host, { regex: Boolean(state.filters.hostRegex) })(host);
}

export function isFiltering() {
  return Boolean(state.filters.host || state.filters.statuses.size || state.filters.matches);
}

export function passesFilters(cell) {
  const { statuses, matches } = state.filters;
  return hostMatches(cell.host)
      && (!statuses.size || statuses.has(cell.status))
      && (!matches || matches.has(cell.id));
}

// Skipped results, and tasks that were only skipped, are hidden unless asked for.
export function wantsSkipped() {
  return state.filters.showSkipped || state.filters.statuses.has("skipped");
}

export function showsRow(cell) {
  return passesFilters(cell) && (wantsSkipped() || cell.status !== "skipped");
}

export function showsTask(taskId) {
  const cells = cellsOfTask(taskId);
  if (isFiltering() && !cells.some(passesFilters)) return false;
  return wantsSkipped() || !isSkippedEverywhere(cells, serverNow());
}

export function shownTaskIds() {
  return [...state.tasks.keys()].filter(showsTask);
}

// Whether every task in view is expanded.
export function allOpen() {
  return shownTaskIds().every((id) => !state.shut.has(id));
}

export function skippedTaskCount() {
  return [...state.tasks.keys()].filter((id) => hasOnlySkips(cellsOfTask(id))).length;
}


// =============================================================================
// Updating
// =============================================================================

export function resetRun(runId) {
  const { plays, tasks, cells, cellsByTask, cellsByHost, shut } = state;
  for (const collection of [plays, tasks, cells, cellsByTask, cellsByHost, shut]) collection.clear();
  Object.assign(state, { runId, run: {}, version: 0, selected: null, soloHost: null, result: false,
                         replaySpeed: 0 });
  Object.assign(state.filters, { matches: null, text: "" });
  resetLog(state.log.order);
}

export function resetLog(order) {
  state.log = { order, version: 0, sequence: [], groups: new Map() };
}

export function applyLog(update) {
  state.log.version  = update.version;
  state.log.sequence = update.order;
  for (const group of update.groups) state.log.groups.set(group.id, group);
}

export function applyUpdate(update) {
  state.run         = update.run;
  state.version     = update.version;
  state.clockOffset = update.now - Date.now() / 1000;
  for (const play of update.plays) state.plays.set(play.id, play);
  const shown  = shownTaskIds();
  const folded = shown.filter((id) => state.shut.has(id)).length;
  const fold   = startsFolded(folded, shown.length - folded, state.prefersFolded);
  for (const task of update.tasks) {
    if (fold && !state.tasks.has(task.id)) state.shut.add(task.id);
    state.tasks.set(task.id, task);
  }
  for (const item of update.cells) {
    const cell = { ...item, play: state.tasks.get(item.task)?.play };
    state.cells.set(cell.id, cell);
    addTo(state.cellsByTask, cell.task, cell);
    addTo(state.cellsByHost, cell.host, cell);
  }
}
