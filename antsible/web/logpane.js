// The log beside the map: task headings that fold, and lines linked to their results.

// =============================================================================
// Imports
// =============================================================================

import { element, formatSeconds, setText, syncChildren }    from "./dom.js";
import { elapsed }                                          from "./format.js";
import { longest, shownStatus, splitHeading, taskProgress } from "./logic.js";
import { createLine, fitNumbers, plainHeading, updateLine } from "./loglines.js";
import { cellsOfTask, isFiltering, serverNow, showsRow, showsTask, state } from "./state.js";


// =============================================================================
// Constants
// =============================================================================

// Enough for a very long read, and few enough to stay quick. The full page has every line.
const MAX_LINES = 4000;

// A recap row keeps its columns; other closing lines wrap as usual.
const RECAP_ROW = / : ok=\d/;


// =============================================================================
// Choosing lines
// =============================================================================

function showsLine(line) {
  if (!line.cell) return true;
  const cell = state.cells.get(line.cell);
  return Boolean(cell) && showsRow(cell) && (!state.soloHost || cell.host === state.soloHost);
}

function readGroup(group, firstNumber) {
  const seen  = new Map();
  const lines = group.lines.map(([text, kind, cell, status, output], index) => {
    const count = seen.get(cell ?? kind) ?? 0;
    seen.set(cell ?? kind, count + 1);
    return { text, kind, cell, status, output, first: count === 0, number: firstNumber + index,
             key: `${group.id}|${cell ?? kind}|${count}` };
  });
  return { id: group.id, task: group.task, lines };
}

function visibleGroup(group) {
  if (!group.task) return group;
  if (!showsTask(group.task)) return null;

  const shown   = group.lines.filter(showsLine);
  const content = shown.some((line) => line.cell);
  if (!content && (isFiltering() || state.soloHost)) return null;
  return { ...group, lines: state.shut.has(group.task) ? shown.filter((line) => !line.cell) : shown };
}

// Keep the newest lines, unless the chosen result lies before them.
function withinLimit(groups) {
  let total = 0;
  let start = groups.length;
  while (start > 0 && total + groups[start - 1].lines.length <= MAX_LINES) {
    start -= 1;
    total += groups[start].lines.length;
  }
  const chosen = groups.findIndex((group) => group.lines.some((line) => line.cell === state.selected));
  if (state.selected === null || chosen === -1 || chosen >= start) return groups.slice(start);

  let end = chosen;
  for (let count = 0; end < groups.length && count <= MAX_LINES; end += 1) count += groups[end].lines.length;
  return groups.slice(chosen, end);
}

// Everything the pane needs: the groups to draw and how many lines there are.
export function readLog() {
  let number   = 1;
  const all    = [];
  const groups = [];
  for (const id of state.log.sequence) {
    const stored = state.log.groups.get(id);
    if (!stored) continue;
    const group = readGroup(stored, number);
    number     += stored.lines.length;
    all.push(...group.lines);
    const shown = visibleGroup(group);
    if (shown) groups.push(shown);
  }
  const shown = groups.reduce((sum, group) => sum + group.lines.length, 0);
  return { groups: withinLimit(groups), total: all.length, hidden: all.length - shown };
}


// =============================================================================
// Drawing
// =============================================================================

function createRow(group, line) {
  const row = createLine(line.cell || (group.task && line.kind === "heading") ? "button" : "div");
  if (group.task && line.kind === "heading") {
    row.dataset.fold = group.task;
    row.title = "Fold or open this task's lines";
  } else if (line.cell) row.title = "Show this result in full";
  return row;
}

function hostCount(taskId) {
  const play = state.plays.get(state.tasks.get(taskId)?.play);
  return play?.hosts.length ?? cellsOfTask(taskId).length;
}

function headingRight(taskId) {
  const cells = cellsOfTask(taskId);
  const done  = cells.filter((cell) => cell.status !== "running").length;
  return `${done}/${hostCount(taskId)}  ${formatSeconds(longest(cells, serverNow()))}`;
}

function sized(node, count) {
  node.style.flexGrow = String(count);
  return node;
}

// A folded task shows how far its hosts have got, split by outcome; the ants for its running
// hosts stand on it (antlayer.js). The bar repeats the heading's count, so it is hidden from
// screen readers.
function drawProgress(row, progress) {
  let bar = row.querySelector(":scope > .task-progress");
  if (!progress) {
    bar?.remove();
    return;
  }
  if (!bar) {
    bar = element("span", "task-progress");
    bar.setAttribute("aria-hidden", "true");
    row.append(bar);
  }
  const left      = progress.total - progress.done;
  const signature = `${progress.total}|${progress.parts.map(({ status, count }) => `${status}:${count}`)}`;
  if (bar.dataset.drawn === signature) return;
  bar.dataset.drawn = signature;

  const track = element("span", "progress-strip");
  track.append(...progress.parts.map(({ status, count }) => sized(element("span", `part ${status}`), count)));
  if (left > 0) track.append(sized(element("span", "part left"), left));
  bar.replaceChildren(track);
}

function updateRow(row, group, line) {
  if (line.kind === "heading" && group.task) {
    const open = !state.shut.has(group.task);
    row.setAttribute("aria-expanded", String(open));
    const { kind, name } = splitHeading(plainHeading(line.text));
    updateLine(row, { number: line.number, text: name, kind, shape: open ? "open" : "closed",
                      right: headingRight(group.task), className: "heading named" });
    drawProgress(row, open ? null : taskProgress(cellsOfTask(group.task), hostCount(group.task)));
    return;
  }
  if (line.kind === "heading" || !line.cell) {
    const heading        = line.kind === "heading";
    const { kind, name } = splitHeading(plainHeading(line.text));
    updateLine(row, { number: line.number, text: heading ? name : line.text, kind: heading ? kind : undefined,
                      className: heading ? "heading named" : RECAP_ROW.test(line.text) ? "table" : "" });
    return;
  }

  const cell   = state.cells.get(line.cell);
  const status = line.status === "running" ? shownStatus(cell, state.run.outcome) : line.status;
  const hit    = Boolean(state.filters.test?.(line.text));
  row.dataset.line = line.cell;
  updateLine(row, {
    number   : line.number,
    text     : line.text,
    output   : line.output,
    shape    : status,
    status   : status ?? "quiet",
    right    : line.first && cell.status !== "skipped" ? elapsed(cell) : "",
    className: `${line.cell === state.selected ? "here" : ""} ${hit ? "hit" : ""}`.trim(),
  });
}

export function renderLog(container, log) {
  fitNumbers(container, log.total);
  syncChildren(container, log.groups.map((group) => group.id), (id) => element("section", id === "end" ? "log-group recap" : "log-group"),
    (node, id) => {
      const group = log.groups.find((item) => item.id === id);
      const lines = new Map(group.lines.map((line) => [line.key, line]));
      syncChildren(node, [...lines.keys()], (key) => createRow(group, lines.get(key)),
                   (row, key) => updateRow(row, group, lines.get(key)));
    });
}

export function describeLog(node, log) {
  const hosts = state.soloHost     ? `${state.soloHost} only`
              : state.filters.host ? `Hosts matching “${state.filters.host}”`
              : "All hosts";
  const parts = [hosts, `${log.total} lines`];
  if (log.hidden) parts.push(`${log.hidden} hidden`);
  const drawn = log.groups.reduce((sum, group) => sum + group.lines.length, 0);
  if (drawn < log.total - log.hidden) parts.push(`showing ${drawn}`);
  setText(node, `${parts.join(" · ")} · secrets masked`);
}

export function emptyText(log) {
  if (log.groups.some((group) => group.task)) return "";
  if (isFiltering() || state.soloHost)        return "Nothing matches these filters.";
  if (!state.runId) return "No runs recorded yet.";
  // A finished run with no tasks (an inventory's read) has only its notices to show.
  return state.run?.outcome && state.run.outcome !== "running" ? "" : "Waiting for the first task.";
}

// How many drawn lines contain the search text.
export function countHits(log) {
  const test = state.filters.test;
  if (!test) return 0;
  return log.groups.reduce((sum, group) => sum + group.lines.filter((line) => test(line.text)).length, 0);
}
