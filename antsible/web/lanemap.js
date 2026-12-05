// The task map: a lane for each host, a box for each result, and a thread between them.

// =============================================================================
// Imports
// =============================================================================

import { element, flash, formatSeconds, setClass, setText, syncChildren } from "./dom.js";
import { MARKS, STATUSES, countStatuses, isQuiet, longest, mapLayout, shortHosts, shownStatus }
  from "./logic.js";
import { cellsOfTask, hostMatches, passesFilters, serverNow, showsTask, state }
  from "./state.js";


// =============================================================================
// Constants
// =============================================================================

// sideWidth: the map at the side (its widest); logMin: what the log needs beside it.
// sideName: the task names and padding beside the boxes when the map is at the side.
const SIZES    = { slimHosts: 5, nameWidth: 328, boxWidth: 11, gapWidth: 6, sideWidth: 400, logMin: 560,
                   sideName: 340 };
const TEN      = 10;
const PROBLEMS = new Set(["failed", "unreachable"]);
const ACTIVE   = new Set(["running", "failed", "unreachable", "interrupted"]);
const NOT_YET  = "pending";


// =============================================================================
// Helpers
// =============================================================================

function shownHosts(play) {
  return play.hosts.filter(hostMatches);
}

function currentHost() {
  return state.soloHost ?? state.cells.get(state.selected)?.host ?? null;
}

// Decide where the map goes and how it is drawn ({ place, kind }), which the stylesheet lays the
// page out by. ``choice`` is the person's: auto, top or side.
export function chooseMap(width, choice = "auto") {
  const most = Math.max(0, ...[...state.plays.values()].map((play) => shownHosts(play).length));
  return mapLayout(most, width, choice, SIZES);
}


// =============================================================================
// Heads
// =============================================================================

function createHead(host) {
  const head = element("button", "lane-head");
  head.dataset.host = host;
  head.title        = `Show only ${host}`;
  head.setAttribute("aria-label", head.title);
  return head;
}

function updateHeads(node, play, kind) {
  const hosts = shownHosts(play);
  if (kind === "slim") {
    const names = shortHosts(play.hosts);
    syncChildren(node, hosts, createHead, (head, host) => {
      setText(head, names.get(host));
      setClass(head, host === currentHost() ? "lane-head is-current" : "lane-head");
    });
    return;
  }
  const starts = kind === "wide"
    ? hosts.map((_, index) => index).filter((index) => index % TEN === 0) : [];
  syncChildren(node, starts.map(String), () => element("span", "range"), (range, key) => {
    const start = Number(key);
    const end   = Math.min(start + TEN, hosts.length);
    range.style.width = `${(end - start) * SIZES.boxWidth + (start ? SIZES.gapWidth : 0)}px`;
    range.title       = `${hosts[start]} to ${hosts[end - 1]}`;
    setText(range, end - start > 2 ? `${start + 1}–${end}` : "");
  });
}


// =============================================================================
// Boxes
// =============================================================================

function createBox() {
  const button = element("button", "lane-cell");
  button.append(element("span", "lane-box"));
  return button;
}

function isDimmed(cell, host) {
  return (cell && !passesFilters(cell)) || (state.soloHost !== null && host !== state.soloHost);
}

function updateBox(button, { host, index, task, cell, linked }) {
  const box    = button.firstElementChild;
  const status = cell ? shownStatus(cell, state.run.outcome) : NOT_YET;
  const before = button.dataset.status;
  if (before !== status) {
    button.dataset.status = status;
    button.title          = `${host}: ${task.name}: ${cell ? status : "not reached"}`;
    button.disabled       = !cell;
    button.setAttribute("aria-label", button.title);
    box.replaceChildren(status === "running" ? element("span", "ant") : MARKS[status] ?? "·");
  }
  if (cell) button.dataset.box = cell.id;

  const classes = ["lane-cell",
    host === currentHost()                     ? "is-current" : "",
    isDimmed(cell, host)                       ? "is-dimmed"  : "",
    linked                                     ? "is-linked"  : "",
    cell && cell.id === state.selected         ? "is-picked"  : "",
    index > 0 && index % TEN === 0             ? "tenth"      : ""];
  setClass(button, classes.filter(Boolean).join(" "));

  const flashing = box.classList.contains("flash") ? " flash" : "";
  setClass(box, `lane-box ${status}${flashing}`);
  if (before && before !== status) flash(box);
}

function updateBar(bar, play, cells) {
  const shown  = cells.filter((cell) => hostMatches(cell.host));
  const counts = { ...countStatuses(shown, state.run.outcome), [NOT_YET]: shownHosts(play).length - shown.length };
  syncChildren(bar, [...STATUSES, NOT_YET], (status) => element("span", status), (part, status) => {
    part.style.flexGrow = String(counts[status]);
    part.hidden         = counts[status] === 0;
    part.title          = `${counts[status]} ${status === NOT_YET ? "not reached" : status}`;
  });
}


// =============================================================================
// Rows
// =============================================================================

function createRow(taskId) {
  const row  = element("div", "lane-row");
  const name = element("button", "lane-name");
  name.dataset.jump = taskId;
  row.append(name, element("div", "lane-boxes"), element("span", "lane-count"));
  return row;
}

function rowClass(play, cells) {
  const statuses = cells.map((cell) => shownStatus(cell, state.run.outcome));
  if (statuses.some((status) => PROBLEMS.has(status))) return "lane-row problem";
  if (statuses.some((status) => ACTIVE.has(status)))   return "lane-row active";
  return isQuiet(cells, play.hosts.length, state.run.outcome) ? "lane-row quiet" : "lane-row";
}

function updateRow(row, play, task, kind, above) {
  const [name, boxes, count] = row.children;
  const cells  = cellsOfTask(task.id);
  const byHost = new Map(cells.map((cell) => [cell.host, cell]));
  const hosts  = shownHosts(play);
  const done   = cells.filter((cell) => cell.status !== "running").length;

  setClass(row, rowClass(play, cells));
  setText(name, `${task.handler ? "Handler: " : ""}${task.name}`);
  name.title = `${task.name}  ${task.path}`;
  setText(count, `${done}/${play.hosts.length} ${formatSeconds(longest(cells, serverNow()))}`);

  const wanted = kind === "bars" ? "lane-bar" : "lane-boxes";
  if (boxes.className !== wanted) {
    boxes.replaceChildren();
    setClass(boxes, wanted);
  }
  if (kind === "bars") {
    updateBar(boxes, play, cells);
    return;
  }
  syncChildren(boxes, hosts, createBox, (button, host) => updateBox(button, {
    host, task, index: hosts.indexOf(host), cell: byHost.get(host),
    linked: byHost.has(host) && above.has(host),
  }));
}


// =============================================================================
// Plays
// =============================================================================

function createPlay() {
  const node = element("section", "lane-play");
  const head = element("div", "lane-heads");
  head.append(element("span", "lane-name cut"), element("div", "lane-boxes"), element("span", "lane-count"));
  node.append(head, element("div", "lane-rows"));
  return node;
}

function updatePlay(node, play, kind) {
  const [head, rows] = node.children;
  const [name, heads] = head.children;
  setText(name, `Play: ${play.name}`);
  name.title = play.name;
  updateHeads(heads, play, kind);

  const shown = play.order.filter((id) => state.tasks.has(id) && showsTask(id));
  let above   = new Set();
  syncChildren(rows, shown, createRow, (row, id) => {
    updateRow(row, play, state.tasks.get(id), kind, above);
    above = new Set(cellsOfTask(id).map((cell) => cell.host));
  });
}

export function renderMap(container, kind) {
  syncChildren(container, [...state.plays.keys()], createPlay,
               (node, id) => updatePlay(node, state.plays.get(id), kind));
}
