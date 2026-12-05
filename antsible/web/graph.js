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
// What a box's text may take: its width inside the padding, and about how wide a character is
// (the name is 13px mono, the rest 11px sans). A long state goes on the second line.
const TEXT_W   = BOX_W - 24;
const NAME_CHAR = 8;
const SMALL_CHAR = 6;
const LONG_STATE = 9;
const SNAP     = 8;
const WAYPOINT_W = 24;
const ARROW    = 8;
const BEVEL    = 8;
const LANE     = 8;
const MAX_PLACE = 20000;
const NOTE_W   = 224;
const NOTE_PAD = 10;
const NOTE_LINE = 16;
const NOTE_CHARS = 26;
const NOTE_MAX_LINES = 12;

const STATE_TEXT = {
  waiting: "Waiting", running: "Running", succeeded: "Succeeded", failed: "Failed",
  "not needed": "Not needed", cancelled: "Cancelled", skipped: "Skipped",
  "waiting for approval": "Waiting for approval",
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

// Text cut to about ``room`` pixels of ``char``-wide characters, ending in … when cut.
function fit(text, room, char) {
  const most = Math.max(1, Math.floor(room / char));
  return text.length > most ? `${text.slice(0, most - 1)}…` : text;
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
  // A line that skips rows gets a waypoint in each row it passes through. Waypoints take a
  // place in their row like steps do, so steps move aside and the line never runs behind one.
  const waypoints = new Map();
  for (const step of steps) {
    for (const before of Object.keys(step.after)) {
      if (!byName.has(before)) continue;
      const from = row.get(before), to = row.get(step.name);
      if (to - from < 2) continue;
      let previous = before;
      const names  = [];
      for (let middle = from + 1; middle < to; middle += 1) {
        const name = `\u0000${before}>${step.name}#${middle}`;
        (rows[middle] ??= []).push({ name, dummy: true, after: { [previous]: "succeeded" } });
        names.push(name);
        previous = name;
      }
      waypoints.set(`${before}>${step.name}`, names);
    }
  }
  return { rows, waypoints };
}

const widthOf = (item) => (item.dummy ? WAYPOINT_W : BOX_W);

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
// The builder's mark on a step: a red dot for a problem, a plain one for a change; none clears it.
export function markNode(group, mark) {
  group.querySelector(".wf-mark")?.remove();
  if (!mark) return;
  const dot = svg("circle", { cx: String(BOX_W - 8), cy: "8", r: "4", class: `wf-mark ${mark.kind}` });
  const said = svg("title");
  said.textContent = mark.kind === "problem" ? `Problem: ${mark.text}` : "Changed";
  dot.append(said);
  group.append(dot);
}

export function drawGraph(container, steps, states = null, choose = null, picked = null, extras = {}) {
  const laid  = rowsOf(steps);
  const rows  = orderRows(laid.rows);
  const spanOf = (items) => items.reduce((sum, item) => sum + widthOf(item), 0) + (items.length - 1) * GAP_X;
  const autoWidth = Math.max(BOX_W, ...rows.map(spanOf)) + 2 * PAD;
  const where = new Map();
  const auto  = new Set();
  rows.forEach((items, row) => {
    let x = (autoWidth - spanOf(items)) / 2;
    for (const item of items) {
      const saved = extras.layout?.[item.name];
      if (saved && !item.dummy) where.set(item.name, { x: saved[0], y: saved[1] });
      else {
        where.set(item.name, { x, y: PAD + row * (BOX_H + GAP_Y) });
        auto.add(item.name);
      }
      x += widthOf(item) + GAP_X;
    }
  });
  for (const item of rows.flat()) if (item.dummy) where.delete(item.name);
  const waypointAt = new Map(rows.flat().filter((item) => item.dummy).map((item) => {
    const index = rows.findIndex((items) => items.includes(item));
    const span  = spanOf(rows[index]);
    let x = (autoWidth - span) / 2;
    for (const other of rows[index]) {
      if (other === item) break;
      x += widthOf(other) + GAP_X;
    }
    return [item.name, { x: x + WAYPOINT_W / 2, y: PAD + index * (BOX_H + GAP_Y) }];
  }));
  const noteBoxes = notePlaces(extras.notes ?? [], where);
  const all  = [...[...where.values()].map((at) => ({ ...at, w: BOX_W, h: BOX_H })), ...noteBoxes];
  const left = Math.min(0, ...all.map((box) => box.x - PAD));
  const top  = Math.min(0, ...all.map((box) => box.y - PAD));
  const width  = Math.max(autoWidth, ...all.map((box) => box.x + box.w + PAD)) - left;
  const height = Math.max(PAD * 2, ...all.map((box) => box.y + box.h + PAD)) - top;

  // The line ends at the back middle of the arrowhead, and the head reaches the step.
  const marker = svg("marker", { id: "wf-arrow", viewBox: "0 0 8 8", refX: "0", refY: "4",
                                 markerUnits: "userSpaceOnUse", markerWidth: String(ARROW),
                                 markerHeight: String(ARROW), orient: "auto" },
                     svg("path", { d: "M0 0 L8 4 L0 8 z", class: "wf-arrowhead" }));
  const lines = [];
  // Each line's parts, so a step being dragged can take its lines along.
  const edges = [];
  // Lines arriving at one step each get a lane of their own in the gap above it.
  const incoming = new Map(steps.map((step) => [step.name, Object.keys(step.after).filter((name) => where.has(name))]));
  for (const step of steps) {
    const to = where.get(step.name);
    for (const [name, wanted] of Object.entries(step.after)) {
      const from = where.get(name);
      if (!from) continue;
      const x1 = from.x + BOX_W / 2, y1 = from.y + BOX_H, x2 = to.x + BOX_W / 2, y2 = to.y - 2 - ARROW;
      const through = auto.has(name) && auto.has(step.name)
        ? (laid.waypoints.get(`${name}>${step.name}`) ?? []).map((point) => waypointAt.get(point)) : [];
      const arriving = incoming.get(step.name);
      const lane = (arriving.indexOf(name) - (arriving.length - 1) / 2) * LANE;
      const route = trace(x1, y1, through, x2, y2, lane);
      const curve = route.path;
      const via = svg("circle", { cx: String(x1), cy: String(y1 + 3), r: "2.5", class: "wf-via" });
      lines.push(via);
      const picked = extras.pickedLine === `${name}>${step.name}` ? " picked" : "";
      const kind   = ["failed", "finished"].includes(wanted) ? wanted : wanted === "succeeded" ? "" : "case";
      const drawn  = svg("path", { d: curve, class: `wf-line ${kind}${picked}`, "marker-end": "url(#wf-arrow)" });
      lines.push(drawn);
      const edge = { from: name, to: step.name, lane, via, drawn, hit: null, label: null };
      edges.push(edge);
      if (extras.chooseLine) {
        // A wide, see-through copy of the line, so it is easy to point at.
        const hit = svg("path", { d: curve, class: "wf-line-hit", tabindex: "0", role: "button",
                                  "aria-label": `Connection from ${name} to ${step.name}` });
        const pick = () => extras.chooseLine(name, step.name);
        hit.addEventListener("click", pick);
        hit.addEventListener("keydown", (event) => {
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            pick();
          }
        });
        lines.push(hit);
        edge.hit = hit;
      }
      if (wanted !== "succeeded") {
        const label = svg("text", { x: route.label.x, y: route.label.y, class: `wf-line-label ${wanted}`,
                                    "text-anchor": route.label.anchor });
        label.textContent = wanted === "failed" ? "on failure" : wanted === "finished" ? "either way" : wanted;
        lines.push(label);
        edge.label = label;
      }
    }
  }

  const boxes = steps.map((step) => {
    const at    = where.get(step.name);
    const state = states?.[step.name]?.state ?? "";
    const group = svg("g", { class: `wf-node ${state.replace(" ", "-")}${step.name === picked ? " picked" : ""}`, transform: `translate(${at.x} ${at.y})`,
                             tabindex: choose ? "0" : "-1", role: choose ? "button" : "img" });
    const title = svg("title");
    const action = { sync: "sync the project", switch: `choose a branch by ${step.target}`, workflow: `run the workflow ${step.target}` }[step.action] ?? `run ${step.target}`;
    const route  = states?.[step.name]?.route ? `, chose ${states[step.name].route}` : "";
    title.textContent = `${step.name}: ${action}${step.when ? `, only if ${step.when}` : ""}${state ? ` (${STATE_TEXT[state] ?? state}${route})` : ""}`;
    const badgeText = state ? (states[step.name].route ? `→ ${states[step.name].route}` : STATE_TEXT[state] ?? state) : "";
    const joins  = Object.keys(step.after).length > 1;
    // A long state ("Waiting for approval") takes the second line, so the name keeps the first.
    const longState = badgeText.length > LONG_STATE;
    const badgeRoom = badgeText.length * SMALL_CHAR + 8;
    const joinRoom  = joins ? 4 * SMALL_CHAR : 0;
    const name = svg("text", { x: "12", y: "22", class: "wf-name" });
    name.textContent = fit(step.name, TEXT_W - (longState ? joinRoom : badgeRoom), NAME_CHAR);
    const what = svg("text", { x: "12", y: "40", class: "wf-what" });
    const doing = { sync: "Sync the project", switch: `Switch: ${step.target}`, workflow: `Workflow: ${step.target}` }[step.action] ?? step.target;
    what.textContent = fit(step.when ? `If ${step.when.replace(/^\{\{\s*|\s*\}\}$/g, "")}` : doing,
                           TEXT_W - (longState ? badgeRoom : joinRoom), SMALL_CHAR);
    const box = step.action === "switch"
      ? svg("rect", { width: BOX_W, height: BOX_H, rx: "26", class: "wf-box switch" })
      : svg("rect", { width: BOX_W, height: BOX_H, rx: "8", class: "wf-box" });
    group.append(title, box, name, what);
    group.setAttribute("data-step", step.name);
    markNode(group, extras.marks?.[step.name]);
    if (state) {
      const badge = svg("text", { x: String(BOX_W - 12), y: longState ? "40" : "22", class: "wf-state", "text-anchor": "end" });
      badge.textContent = badgeText;
      group.append(badge);
    }
    if (joins) {
      const join = svg("text", { x: String(BOX_W - 12), y: longState ? "22" : "40", class: "wf-what", "text-anchor": "end" });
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
  if (extras.connect) boxes.forEach((group, index) => addPort(drawing, group, steps[index].name, extras.connect));
  addZoom(container, drawing, width, height);
  if (extras.move) {
    // Lines touching a step follow it while it is dragged, straight to their ends.
    const follow = (name) => (x, y) => {
      where.set(name, { x, y });
      for (const edge of edges) {
        if (edge.from !== name && edge.to !== name) continue;
        const from = where.get(edge.from), to = where.get(edge.to);
        const route = trace(from.x + BOX_W / 2, from.y + BOX_H, [], to.x + BOX_W / 2, to.y - 2 - ARROW, edge.lane);
        edge.drawn.setAttribute("d", route.path);
        edge.hit?.setAttribute("d", route.path);
        edge.via.setAttribute("cx", String(from.x + BOX_W / 2));
        edge.via.setAttribute("cy", String(from.y + BOX_H + 3));
        if (edge.label) {
          edge.label.setAttribute("x", String(route.label.x));
          edge.label.setAttribute("y", String(route.label.y));
          edge.label.setAttribute("text-anchor", route.label.anchor);
        }
      }
    };
    boxes.forEach((group, index) => draggable(drawing, group, { ...where.get(steps[index].name) },
      (x, y) => extras.move("step", steps[index].name, x, y), () => choose?.(steps[index]),
      follow(steps[index].name)));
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
function draggable(drawing, group, start, moved, clicked, following = null) {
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
      following?.(start.x + shift.x, start.y + shift.y);
    };
    const finish = (dropped) => {
      group.removeEventListener("pointermove", move);
      group.removeEventListener("pointerup", up);
      group.removeEventListener("pointercancel", cancel);
      drawing.style.overflow = "";
      group.classList.remove("dragging");
      if (!dropped) {
        group.setAttribute("transform", `translate(${start.x} ${start.y})`);
        following?.(start.x, start.y);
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

// A handle at the bottom of a step: drag from it onto another step to connect them.
function addPort(drawing, group, name, connect) {
  group.dataset.step = name;
  const port = svg("g", { class: "wf-port", transform: `translate(${BOX_W / 2} ${BOX_H})`,
                          tabindex: "-1", "aria-hidden": "true" },
                   svg("circle", { r: "11", class: "wf-port-hit" }), svg("circle", { r: "5", class: "wf-port-dot" }));
  group.append(port);
  port.addEventListener("pointerdown", (event) => {
    event.preventDefault();
    event.stopPropagation();
    capture(port, event);
    const toDrawing = (x, y) => {
      const point = drawing.createSVGPoint();
      point.x = x;
      point.y = y;
      return point.matrixTransform(drawing.getScreenCTM().inverse());
    };
    const start = toDrawing(event.clientX, event.clientY);
    const line  = svg("path", { class: "wf-line wf-line-drawing" });
    drawing.style.overflow = "visible";
    drawing.append(line);
    const move = (next) => {
      const end = toDrawing(next.clientX, next.clientY);
      line.setAttribute("d", `M${start.x} ${start.y} L${end.x} ${end.y}`);
      for (const node of drawing.querySelectorAll(".wf-node.drop-target")) node.classList.remove("drop-target");
      targetAt(next)?.classList.add("drop-target");
    };
    const targetAt = (at) => document.elementsFromPoint(at.clientX, at.clientY)
      .map((node) => node.closest?.(".wf-node")).find((node) => node && node !== group) ?? null;
    const up = (done) => {
      port.removeEventListener("pointermove", move);
      port.removeEventListener("pointerup", up);
      line.remove();
      drawing.style.overflow = "";
      for (const node of drawing.querySelectorAll(".wf-node.drop-target")) node.classList.remove("drop-target");
      const target = targetAt(done);
      if (target?.dataset.step) connect(name, target.dataset.step);
    };
    port.addEventListener("pointermove", move);
    port.addEventListener("pointerup", up);
  });
}

// Zoom buttons over a drawing, and Ctrl+scroll. The zoom is kept on the holder between redraws.
const ZOOMS = [0.25, 0.33, 0.5, 0.67, 0.8, 1, 1.25, 1.5, 2];

function addZoom(container, drawing, width, height) {
  const apply = () => {
    const zoom = Number(container.dataset.zoom || 0);
    if (!zoom) {
      drawing.style.removeProperty("width");
      drawing.style.removeProperty("height");
      drawing.style.removeProperty("max-width");
      return;
    }
    Object.assign(drawing.style, { width: `${width * zoom}px`, height: `${height * zoom}px`, maxWidth: "none" });
  };
  const current = () => Number(container.dataset.zoom || 0) || drawing.getBoundingClientRect().width / width || 1;
  const set = (zoom) => {
    container.dataset.zoom = zoom ? String(zoom) : "";
    apply();
    label.textContent = zoom ? `${Math.round(zoom * 100)}%` : "Fit";
  };
  const step = (direction) => {
    const now  = current();
    const next = direction > 0 ? ZOOMS.find((zoom) => zoom > now + 0.01) ?? ZOOMS.at(-1)
                               : [...ZOOMS].reverse().find((zoom) => zoom < now - 0.01) ?? ZOOMS[0];
    set(next);
  };
  const bar   = document.createElement("div");
  bar.className = "zoom-bar";
  const button = (text, title, act) => {
    const node = document.createElement("button");
    node.type = "button";
    node.className = "chip";
    node.textContent = text;
    node.title = title;
    node.setAttribute("aria-label", title);
    node.addEventListener("click", act);
    return node;
  };
  const label = button("Fit", "Fit the drawing to its space", () => set(0));
  bar.append(button("−", "Zoom out", () => step(-1)), label, button("+", "Zoom in", () => step(1)),
             button("100%", "Actual size", () => set(1)));
  container.querySelector(".zoom-bar")?.remove();
  container.prepend(bar);
  if (!container.dataset.zoomWheel) {
    container.dataset.zoomWheel = "1";
    container.addEventListener("wheel", (event) => {
      if (!event.ctrlKey) return;
      event.preventDefault();
      container.querySelector(".zoom-bar")?.dispatchEvent(new CustomEvent("zoom", { detail: Math.sign(-event.deltaY) }));
    }, { passive: false });
  }
  bar.addEventListener("zoom", (event) => step(event.detail));
  set(Number(container.dataset.zoom || 0));
}

// A trace, as on a circuit board: straight runs at right angles with 45° corners, down from a
// step, across in its own lane, and down into the next, passing through any waypoints.
function trace(x1, y1, points, x2, y2, lane) {
  const stops = [{ x: x1, y: y1 }];
  for (const point of points) stops.push({ x: point.x, y: point.y }, { x: point.x, y: point.y + BOX_H });
  stops.push({ x: x2, y: y2 });
  let path  = `M${x1} ${y1}`;
  let label = { x: x2 + 6, y: (y1 + y2) / 2, anchor: "start" };
  for (let index = 0; index + 1 < stops.length; index += 1) {
    const a = stops[index], b = stops[index + 1];
    const inRow = index % 2 === 1;
    if (inRow || Math.abs(a.x - b.x) < 1) {
      path += ` L${b.x} ${b.y}`;
      if (index + 2 === stops.length) label = { x: b.x + 6, y: (a.y + b.y) / 2 + 4, anchor: "start" };
      continue;
    }
    const last  = index + 2 === stops.length;
    const run   = (a.y + b.y) / 2 + (last ? lane : 0);
    const way   = Math.sign(b.x - a.x);
    const bevel = Math.max(0, Math.min(BEVEL, Math.abs(b.x - a.x) / 2, run - a.y - 1, b.y - run - 1));
    path += ` L${a.x} ${run - bevel} L${a.x + way * bevel} ${run} L${b.x - way * bevel} ${run}`
          + ` L${b.x} ${run + bevel} L${b.x} ${b.y}`;
    if (last) label = { x: (a.x + b.x) / 2, y: run - 5, anchor: "middle" };
  }
  return { path, label };
}

function snap(value) {
  return Math.max(-MAX_PLACE, Math.min(MAX_PLACE, Math.round(value / SNAP) * SNAP));
}
