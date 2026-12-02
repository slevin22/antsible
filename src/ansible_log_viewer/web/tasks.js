// The task list: one fixed-height line per task, with a permanent place for every host.

// =============================================================================
// Imports
// =============================================================================

import { element, flash, hostButton, setClass, setText, syncChildren } from "./dom.js";
import { MARKS, STATUSES, isQuiet, shownStatus, slotCapacity }        from "./logic.js";
import { createRow, updateRow }                                       from "./rows.js";
import { cellAt, cellsOfTask, hostMatches, passesFilters, showsRow, showsTask, state }
  from "./state.js";


// =============================================================================
// Constants
// =============================================================================

const SLOT_SIZES = { slotWidth: 22, nameWidth: 340, maximum: 40 };


// =============================================================================
// Helpers
// =============================================================================

function shownHosts(play) {
  return play.hosts.filter(hostMatches);
}

function usesBar(play, width) {
  return shownHosts(play).length > slotCapacity(width, SLOT_SIZES);
}

function shownTasks(play) {
  return play.order.filter((id) => state.tasks.has(id) && showsTask(id));
}


// =============================================================================
// Slots and bars
// =============================================================================

function updateSlot(slot, host, task, isNew) {
  const cell   = cellAt(task.id, host);
  const status = cell ? shownStatus(cell, state.run.outcome) : "pending";
  const faded  = cell && !passesFilters(cell) ? " faded" : "";
  const picked = cell && cell.id === state.selected ? " selected" : "";
  const before = slot.dataset.status;

  if (before !== status) {
    slot.dataset.status = status;
    slot.title          = `${host}: ${task.name}: ${status}`;
    slot.setAttribute("aria-label", slot.title);
    slot.disabled       = !cell;
    setText(slot, MARKS[status] ?? "·");
  }
  if (cell) slot.dataset.cell = cell.id;

  const flashing = slot.classList.contains("flash") ? " flash" : "";
  setClass(slot, `slot ${status}${faded}${picked}${flashing}`);
  if (before && before !== status && !isNew) flash(slot);
}

function updateBar(bar, play, task) {
  const cells  = cellsOfTask(task.id).filter((cell) => hostMatches(cell.host));
  const counts = STATUSES.map((status) =>
    [status, cells.filter((cell) => shownStatus(cell, state.run.outcome) === status).length]);
  const waiting = shownHosts(play).length - cells.length;

  syncChildren(bar, [...STATUSES, "pending"],
    (status) => element("span", `segment ${status}`),
    (segment, status) => {
      const count = status === "pending" ? waiting : counts.find(([name]) => name === status)[1];
      segment.style.flexGrow = String(count);
      segment.title          = `${count} ${status}`;
    });
  bar.title = [...counts, ["not started", waiting]].filter(([, count]) => count > 0)
    .map(([status, count]) => `${count} ${status}`).join(", ");
}


// =============================================================================
// Tasks
// =============================================================================

function createTask(taskId) {
  const node = element("section", "task");
  const line = element("div", "line");
  const head = element("button", "task-head");
  head.dataset.task = taskId;
  head.append(element("span", "caret"), element("span", "task-name"));
  line.append(head, element("div", "places"), element("span", "progress"));
  node.append(line, element("div", "rows"));
  return node;
}

function updateTask(node, play, task, width) {
  const [line, rows]           = node.children;
  const [head, places, progress] = line.children;
  const [caret, name]          = head.children;
  const cells = cellsOfTask(task.id);
  const hosts = shownHosts(play);
  const open  = state.open.has(task.id);
  const bar   = usesBar(play, width);
  const done  = cells.filter((cell) => cell.status !== "running").length;
  const quiet = isQuiet(cells, play.hosts.length, state.run.outcome);

  setClass(node, `task${quiet ? " quiet" : ""}${open ? " open" : ""}`);
  head.setAttribute("aria-expanded", String(open));
  setText(caret,    open ? "▾" : "▸");
  setText(name,     `${task.handler ? "Handler: " : ""}${task.name}`);
  head.title = `${task.name}  ${task.path}`;
  setText(progress, `${done}/${play.hosts.length}`);

  const kind = bar ? "bar-chart" : "slots";
  if (!places.classList.contains(kind)) {
    places.replaceChildren();
    setClass(places, `places ${kind}`);
  }
  if (bar) {
    updateBar(places, play, task);
  } else {
    syncChildren(places, hosts, () => element("button", "slot"),
                 (slot, host) => updateSlot(slot, host, task, !slot.dataset.status));
  }
  updateRows(rows, play, task, open);
}

function updateRows(rows, play, task, open) {
  const position = new Map(play.hosts.map((host, index) => [host, index]));
  const visible  = open ? cellsOfTask(task.id).filter(showsRow)
    .sort((a, b) => position.get(a.host) - position.get(b.host)) : [];
  syncChildren(rows, visible.map((cell) => cell.id), createRow,
               (row, id) => updateRow(row, state.cells.get(id), state.cells.get(id).host));
}


// =============================================================================
// Plays
// =============================================================================

function createPlay() {
  const node = element("section", "play");
  node.append(element("div", "play-head"), element("div", "tasks"), element("div", "notices"));
  node.firstElementChild.append(element("h2"), element("div", "host-names"), element("span", "progress"));
  return node;
}

function updatePlay(node, play, width) {
  const [head, tasks, notices] = node.children;
  const [title, names]         = head.children;
  setText(title, `Play: ${play.name}`);
  setClass(names, usesBar(play, width) ? "host-names bar-chart" : "host-names");
  syncChildren(names, usesBar(play, width) ? [] : shownHosts(play),
               (host) => hostButton(host, "host-name"), () => {});

  syncChildren(tasks, shownTasks(play), createTask,
               (line, id) => updateTask(line, play, state.tasks.get(id), width));
  syncChildren(notices, play.notices.map((_, index) => String(index)),
               () => element("p", "notice"),
               (line, index) => setText(line, play.notices[index]));
}

export function renderTasks(container) {
  const width = container.clientWidth;
  syncChildren(container, [...state.plays.keys()], createPlay,
               (node, id) => updatePlay(node, state.plays.get(id), width));
}
