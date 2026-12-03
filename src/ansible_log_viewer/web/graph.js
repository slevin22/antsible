// A workflow drawn as a graph: each step a box, in rows by how many steps come before it, with
// a line from each step to the steps that wait for it. Lines to steps that run on failure are
// dashed and say so. With states given, each box shows how its step stands.

// =============================================================================
// Imports
// =============================================================================

import { svg } from "./shapes.js";


// =============================================================================
// Constants
// =============================================================================

const BOX_W   = 184;
const BOX_H   = 56;
const GAP_X   = 32;
const GAP_Y   = 44;
const PAD     = 12;
const MAX_TEXT = 24;
const SNAP     = 8;
const MAX_PLACE = 20000;
const NOTE_W   = 224;
const NOTE_PAD = 10;
const NOTE_LINE = 16;
const NOTE_CHARS = 26;
const NOTE_MAX_LINES = 12;

const STATE_TEXT = {
  waiting: "Waiting", running: "Running", succeeded: "Succeeded", failed: "Failed",
  "not needed": "Not needed", cancelled: "Cancelled", skipped: "Skipped",
};


// =============================================================================
// Helpers
// =============================================================================

// Keep pointer events coming to a node while dragging; harmless when the pointer is gone.
function capture(node, event) {
  try {
    node.setPointerCapture(event.pointerId);
  } catch {
    // The drag still works while the pointer stays over the node.
  }
}

function cut(text) {
  return text.length > MAX_TEXT ? `${text.slice(0, MAX_TEXT - 1)}…` : text;
}

// Rows: a step goes one row below the lowest step it waits for.
function rowsOf(steps) {
  const byName = new Map(steps.map((step) => [step.name, step]));
  const row    = new Map();
  const place  = (name, seen = new Set()) => {
    if (row.has(name)) return row.get(name);
    if (seen.has(name)) return 0;
    seen.add(name);
    const before = Object.keys(byName.get(name)?.after ?? {}).filter((other) => byName.has(other));
    const found  = before.length ? 1 + Math.max(...before.map((other) => place(other, seen))) : 0;
    row.set(name, found);
    return found;
  };
  steps.forEach((step) => place(step.name));
  const rows = [];
  for (const step of steps) (rows[row.get(step.name)] ??= []).push(step);
  return rows;
}

// Order each row by where the steps it waits for sit, so lines cross less.
function orderRows(rows) {
  const column = new Map();
  rows.forEach((items, index) => {
    if (index > 0) {
      const middle = (step) => {
        const before = Object.keys(step.after).map((name) => column.get(name)).filter((value) => value !== undefined);
        return before.length ? before.reduce((sum, value) => sum + value, 0) / before.length : 0;
      };
      items.sort((a, b) => middle(a) - middle(b));
    }
    items.forEach((step, place) => column.set(step.name, place - (items.length - 1) / 2));
  });
  return rows;
}


// =============================================================================
// Core logic
// =============================================================================

// Draw ``steps`` ({name, action, target, after, join}) into ``container``. ``states`` maps a
// step's name to {state, run}; ``choose(step)`` is called when a box is chosen.
// ``picked`` names a step to outline, as the builder does for the one being edited.
// ``extras`` may hold ``layout`` (saved places of steps), ``notes``, and, in the builder,
// ``move(kind, name, x, y)`` for dragging steps and notes, ``chooseNote(note)`` and
// ``pickedNote``.
export function drawGraph(container, steps, states = null, choose = null, picked = null, extras = {}) {
  const rows  = orderRows(rowsOf(steps));
  const autoWidth = Math.max(1, ...rows.map((items) => items.length)) * (BOX_W + GAP_X) - GAP_X + 2 * PAD;
  const where = new Map();
  rows.forEach((items, row) => {
    const span = items.length * (BOX_W + GAP_X) - GAP_X;
    items.forEach((step, place) => {
      const saved = extras.layout?.[step.name];
      where.set(step.name, saved ? { x: saved[0], y: saved[1] }
        : { x: (autoWidth - span) / 2 + place * (BOX_W + GAP_X), y: PAD + row * (BOX_H + GAP_Y) });
    });
  });
  const noteBoxes = notePlaces(extras.notes ?? [], where);
  const all  = [...[...where.values()].map((at) => ({ ...at, w: BOX_W, h: BOX_H })), ...noteBoxes];
  const left = Math.min(0, ...all.map((box) => box.x - PAD));
  const top  = Math.min(0, ...all.map((box) => box.y - PAD));
  const width  = Math.max(autoWidth, ...all.map((box) => box.x + box.w + PAD)) - left;
  const height = Math.max(PAD * 2, ...all.map((box) => box.y + box.h + PAD)) - top;

  const marker = svg("marker", { id: "wf-arrow", viewBox: "0 0 8 8", refX: "7", refY: "4",
                                 markerWidth: "8", markerHeight: "8", orient: "auto-start-reverse" },
                     svg("path", { d: "M0 0 L8 4 L0 8 z", class: "wf-arrowhead" }));
  const lines = [];
  for (const step of steps) {
    const to = where.get(step.name);
    for (const [name, wanted] of Object.entries(step.after)) {
      const from = where.get(name);
      if (!from) continue;
      const x1 = from.x + BOX_W / 2, y1 = from.y + BOX_H, x2 = to.x + BOX_W / 2, y2 = to.y - 2;
      const bend = (y2 - y1) / 2;
      lines.push(svg("path", { d: `M${x1} ${y1} C${x1} ${y1 + bend} ${x2} ${y2 - bend} ${x2} ${y2}`,
                               class: `wf-line ${["failed", "finished"].includes(wanted) ? wanted : wanted === "succeeded" ? "" : "case"}`,
                               "marker-end": "url(#wf-arrow)" }));
      if (wanted !== "succeeded") {
        // Three quarters along the curve, near the step it leads to and clear of boxes passed on the way.
        const t = 0.75, u = 1 - t;
        const at = (p0, p1, p2, p3) => u ** 3 * p0 + 3 * u * u * t * p1 + 3 * u * t * t * p2 + t ** 3 * p3;
        const label = svg("text", { x: at(x1, x1, x2, x2) + 6, y: at(y1, y1 + bend, y2 - bend, y2),
                                    class: `wf-line-label ${wanted}` });
        label.textContent = wanted === "failed" ? "on failure" : wanted === "finished" ? "either way" : wanted;
        lines.push(label);
      }
    }
  }

  const boxes = steps.map((step) => {
    const at    = where.get(step.name);
    const state = states?.[step.name]?.state ?? "";
    const group = svg("g", { class: `wf-node ${state.replace(" ", "-")}${step.name === picked ? " picked" : ""}`, transform: `translate(${at.x} ${at.y})`,
                             tabindex: choose ? "0" : "-1", role: choose ? "button" : "img" });
    const title = svg("title");
    const action = { sync: "sync the project", switch: `choose a branch by ${step.target}` }[step.action] ?? `run ${step.target}`;
    const route  = states?.[step.name]?.route ? `, chose ${states[step.name].route}` : "";
    title.textContent = `${step.name}: ${action}${step.when ? `, only if ${step.when}` : ""}${state ? ` (${STATE_TEXT[state] ?? state}${route})` : ""}`;
    const name = svg("text", { x: "12", y: "22", class: "wf-name" });
    name.textContent = cut(step.name);
    const what = svg("text", { x: "12", y: "40", class: "wf-what" });
    const doing = { sync: "Sync the project", switch: `Switch: ${step.target}` }[step.action] ?? step.target;
    what.textContent = cut(step.when ? `If ${step.when.replace(/^\{\{\s*|\s*\}\}$/g, "")}` : doing);
    const box = step.action === "switch"
      ? svg("rect", { width: BOX_W, height: BOX_H, rx: "26", class: "wf-box switch" })
      : svg("rect", { width: BOX_W, height: BOX_H, rx: "8", class: "wf-box" });
    group.append(title, box, name, what);
    if (state) {
      const badge = svg("text", { x: String(BOX_W - 12), y: "22", class: "wf-state", "text-anchor": "end" });
      const route = states?.[step.name]?.route;
      badge.textContent = route ? `→ ${route}` : STATE_TEXT[state] ?? state;
      group.append(badge);
    }
    if (Object.keys(step.after).length > 1) {
      const join = svg("text", { x: String(BOX_W - 12), y: "40", class: "wf-what", "text-anchor": "end" });
      join.textContent = step.join === "any" ? "any" : "all";
      group.append(join);
    }
    if (choose) {
      // In the builder a press is a click unless it drags; see draggable().
      if (!extras.move) group.addEventListener("click", () => choose(step));
      group.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          choose(step);
        }
      });
    }
    return group;
  });

  const notes = noteBoxes.map((box) => drawNote(box, extras));
  const drawing = svg("svg", { viewBox: `${left} ${top} ${width} ${height}`, width: String(width), height: String(height),
                               class: "wf-graph", role: "group", "aria-label": "Workflow steps" },
                      svg("defs", {}, marker), ...notes, ...lines, ...boxes);
  drawing.style.setProperty("--graph-width", `${width}px`);
  container.replaceChildren(drawing);
  if (extras.move) {
    boxes.forEach((group, index) => draggable(drawing, group, where.get(steps[index].name),
      (x, y) => extras.move("step", steps[index].name, x, y), () => choose?.(steps[index])));
    notes.forEach((group, index) => draggable(drawing, group, noteBoxes[index],
      (x, y) => extras.move("note", noteBoxes[index].note.name, x, y), () => extras.chooseNote?.(noteBoxes[index].note)));
  }
}

// Notes go where they were put; the rest stack to the right of the steps.
function notePlaces(notes, where) {
  let right = Math.max(0, ...[...where.values()].map((at) => at.x + BOX_W)) + GAP_X;
  let below = PAD;
  return notes.map((note) => {
    const lines = wrap(note.text);
    const box   = { note, lines, w: NOTE_W, h: lines.length * NOTE_LINE + 2 * NOTE_PAD };
    if (note.at) return { ...box, x: note.at[0], y: note.at[1] };
    const placed = { ...box, x: right, y: below };
    below += box.h + GAP_Y / 2;
    if (below > 600) { right += NOTE_W + GAP_X; below = PAD; }
    return placed;
  });
}

function wrap(text) {
  const lines = [];
  for (const paragraph of text.split("\n")) {
    let line = "";
    for (const word of paragraph.split(/\s+/)) {
      if (line && (line + " " + word).length > NOTE_CHARS) {
        lines.push(line);
        line = word;
      } else {
        line = line ? `${line} ${word}` : word;
      }
    }
    lines.push(line);
  }
  return lines.slice(0, NOTE_MAX_LINES);
}

function drawNote(box, extras) {
  const group = svg("g", { class: `wf-note${box.note.name === extras.pickedNote ? " picked" : ""}`,
                           transform: `translate(${box.x} ${box.y})`, tabindex: extras.move ? "0" : "-1" });
  group.append(svg("rect", { width: box.w, height: box.h, rx: "4", class: "wf-note-box" }));
  box.lines.forEach((line, index) => {
    const text = svg("text", { x: String(NOTE_PAD), y: String(NOTE_PAD + 12 + index * NOTE_LINE), class: "wf-note-text" });
    text.textContent = line;
    group.append(text);
  });
  return group;
}

// Drag a box in the drawing; a press without a move is a click.
function draggable(drawing, group, start, moved, clicked) {
  group.addEventListener("pointerdown", (event) => {
    event.preventDefault();
    capture(group, event);
    const scale = drawing.getScreenCTM()?.a || 1;
    const from  = { x: event.clientX, y: event.clientY };
    let shift   = { x: 0, y: 0 };
    // While dragging, the box may go past the drawing's edge; it stays visible and on top, and
    // the drawing grows to hold it once it is dropped.
    drawing.style.overflow = "visible";
    group.parentNode.append(group);
    group.classList.add("dragging");
    const move  = (next) => {
      shift = { x: (next.clientX - from.x) / scale, y: (next.clientY - from.y) / scale };
      group.setAttribute("transform", `translate(${start.x + shift.x} ${start.y + shift.y})`);
    };
    const finish = (dropped) => {
      group.removeEventListener("pointermove", move);
      group.removeEventListener("pointerup", up);
      group.removeEventListener("pointercancel", cancel);
      drawing.style.overflow = "";
      group.classList.remove("dragging");
      if (!dropped) {
        group.setAttribute("transform", `translate(${start.x} ${start.y})`);
        return;
      }
      if (Math.hypot(shift.x, shift.y) < 3) clicked();
      else moved(snap(start.x + shift.x), snap(start.y + shift.y));
    };
    const up     = () => finish(true);
    const cancel = () => finish(false);
    group.addEventListener("pointermove", move);
    group.addEventListener("pointerup", up);
    group.addEventListener("pointercancel", cancel);
  });
}

function snap(value) {
  return Math.max(-MAX_PLACE, Math.min(MAX_PLACE, Math.round(value / SNAP) * SNAP));
}
