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

const STATE_TEXT = {
  waiting: "Waiting", running: "Running", succeeded: "Succeeded", failed: "Failed",
  "not needed": "Not needed", cancelled: "Cancelled",
};


// =============================================================================
// Helpers
// =============================================================================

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
export function drawGraph(container, steps, states = null, choose = null) {
  const rows  = orderRows(rowsOf(steps));
  const width = Math.max(...rows.map((items) => items.length)) * (BOX_W + GAP_X) - GAP_X + 2 * PAD;
  const height = rows.length * (BOX_H + GAP_Y) - GAP_Y + 2 * PAD;
  const where = new Map();
  rows.forEach((items, row) => {
    const span = items.length * (BOX_W + GAP_X) - GAP_X;
    items.forEach((step, place) => {
      where.set(step.name, { x: (width - span) / 2 + place * (BOX_W + GAP_X), y: PAD + row * (BOX_H + GAP_Y) });
    });
  });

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
                               class: `wf-line ${wanted}`, "marker-end": "url(#wf-arrow)" }));
      if (wanted !== "succeeded") {
        const label = svg("text", { x: (x1 + x2) / 2 + 6, y: (y1 + y2) / 2, class: `wf-line-label ${wanted}` });
        label.textContent = wanted === "failed" ? "on failure" : "either way";
        lines.push(label);
      }
    }
  }

  const boxes = steps.map((step) => {
    const at    = where.get(step.name);
    const state = states?.[step.name]?.state ?? "";
    const group = svg("g", { class: `wf-node ${state.replace(" ", "-")}`, transform: `translate(${at.x} ${at.y})`,
                             tabindex: choose ? "0" : "-1", role: choose ? "button" : "img" });
    const title = svg("title");
    title.textContent = `${step.name}: ${step.action === "sync" ? "sync the project" : `run ${step.target}`}${state ? ` (${STATE_TEXT[state] ?? state})` : ""}`;
    const name = svg("text", { x: "12", y: "22", class: "wf-name" });
    name.textContent = cut(step.name);
    const what = svg("text", { x: "12", y: "40", class: "wf-what" });
    what.textContent = cut(step.action === "sync" ? "Sync the project" : step.target);
    group.append(title, svg("rect", { width: BOX_W, height: BOX_H, rx: "8", class: "wf-box" }), name, what);
    if (state) {
      const badge = svg("text", { x: String(BOX_W - 12), y: "22", class: "wf-state", "text-anchor": "end" });
      badge.textContent = STATE_TEXT[state] ?? state;
      group.append(badge);
    }
    if (step.join === "any" && Object.keys(step.after).length > 1) {
      const any = svg("text", { x: String(BOX_W - 12), y: "40", class: "wf-what", "text-anchor": "end" });
      any.textContent = "any";
      group.append(any);
    }
    if (choose) {
      group.addEventListener("click", () => choose(step));
      group.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          choose(step);
        }
      });
    }
    return group;
  });

  const drawing = svg("svg", { viewBox: `0 0 ${width} ${height}`, width: String(width), height: String(height),
                               class: "wf-graph", role: "group", "aria-label": "Workflow steps" },
                      svg("defs", {}, marker), ...lines, ...boxes);
  drawing.style.setProperty("--graph-width", `${width}px`);
  container.replaceChildren(drawing);
}
