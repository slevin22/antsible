// The page's copy of a run, and what the viewer has chosen to look at.

// =============================================================================
// Imports
// =============================================================================

import { hasOnlySkips, isSkippedEverywhere } from "./logic.js";


// =============================================================================
// State
// =============================================================================

export const state = {
  runId       : null,
  run         : {},
  version     : 0,
  clockOffset : 0,
  plays       : new Map(),
  tasks       : new Map(),
  cells       : new Map(),
  cellsByTask : new Map(),
  cellsByHost : new Map(),

  filters  : { host: "", statuses: new Set(), matches: null, showSkipped: false },
  open     : new Set(),
  selected : null,
  soloHost : null,
  view     : "tasks",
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

export function hostMatches(host) {
  return host.toLowerCase().includes(state.filters.host);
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
  const shown = shownTaskIds();
  return shown.length > 0 && shown.every((id) => state.open.has(id));
}

export function skippedTaskCount() {
  return [...state.tasks.keys()].filter((id) => hasOnlySkips(cellsOfTask(id))).length;
}


// =============================================================================
// Updating
// =============================================================================

export function resetRun(runId) {
  const { plays, tasks, cells, cellsByTask, cellsByHost, open } = state;
  for (const collection of [plays, tasks, cells, cellsByTask, cellsByHost, open]) collection.clear();
  Object.assign(state, { runId, run: {}, version: 0, selected: null, soloHost: null });
  state.filters.matches = null;
}

export function applyUpdate(update) {
  state.run         = update.run;
  state.version     = update.version;
  state.clockOffset = update.now - Date.now() / 1000;
  for (const play of update.plays) state.plays.set(play.id, play);
  for (const task of update.tasks) state.tasks.set(task.id, task);
  for (const item of update.cells) {
    const cell = { ...item, play: state.tasks.get(item.task)?.play };
    state.cells.set(cell.id, cell);
    addTo(state.cellsByTask, cell.task, cell);
    addTo(state.cellsByHost, cell.host, cell);
  }
}
