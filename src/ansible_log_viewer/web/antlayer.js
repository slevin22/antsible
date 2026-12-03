// Ants that stand for running hosts, each on the progress bar of the task its host is running.
// They stand in a row from the end of the line, just before the count, back toward the task's
// name, a fixed distance apart; a bar holds only as many as fit before reaching the name, so an
// ant never covers text. When a host moves on, its ant moves to the next bar at once. They live in one layer
// inside the log, so the bars' own redrawing leaves them be.

// =============================================================================
// Imports
// =============================================================================

import { element } from "./dom.js";


// =============================================================================
// Constants
// =============================================================================

export const MAX_ANTS = 16;

const ANT_PX  = 10;
const SLOT_PX = 14;
const GAP_PX  = 8;


// =============================================================================
// Helpers
// =============================================================================

function layerOf(container) {
  let layer = container.querySelector(":scope > .ant-layer");
  if (!layer) {
    layer = element("div", "ant-layer");
    layer.dataset.fixed = "";
    layer.setAttribute("aria-hidden", "true");
    container.prepend(layer);
  }
  return layer;
}

function antFor(layer, host) {
  const found = [...layer.children].find((ant) => ant.dataset.host === host);
  if (found) return found;
  const ant = element("span", "host-ant");
  ant.dataset.host = host;
  ant.title        = host;
  ant.append(element("span", "ant"));
  layer.append(ant);
  return ant;
}

// The room on a bar between the end of the task's name and the count at the end of the line.
// ``x`` is where the first ant stands, at the end, in the log's content coordinates so that ants
// scroll with the lines.
function roomOn(bar, container, view) {
  const row   = bar.parentElement;
  const range = document.createRange();
  range.selectNodeContents(row.querySelector(":scope > .text-part"));
  const text  = Math.max(...[...range.getClientRects()].map((rect) => rect.right));
  const count = row.querySelector(":scope > .right").getBoundingClientRect();
  const box   = bar.getBoundingClientRect();
  const start = text + GAP_PX;
  const end   = count.width ? count.left - GAP_PX : box.right;
  return {
    x       : end - ANT_PX - view.left + container.scrollLeft,
    y       : box.top - view.top + container.scrollTop - ANT_PX + 1,
    capacity: Math.max(0, Math.floor((end - start - ANT_PX) / SLOT_PX) + 1),
  };
}


// =============================================================================
// Drawing
// =============================================================================

// Put each ant on its task's bar. A host whose task is open, filtered out or not drawn has no
// bar to stand on, and one past the room on its bar has no place, so its ant leaves until there
// is one.
export function placeAnts(container, places) {
  const layer  = layerOf(container);
  const view   = container.getBoundingClientRect();
  const placed = new Set();
  const rooms  = new Map();
  for (const { host, task, slot } of places) {
    const bar = container.querySelector(`[data-fold="${CSS.escape(task)}"] > .task-progress`);
    if (!bar) continue;
    if (!rooms.has(task)) rooms.set(task, roomOn(bar, container, view));
    const room = rooms.get(task);
    if (slot >= room.capacity) continue;
    placed.add(host);
    const x = room.x - slot * SLOT_PX;
    antFor(layer, host).style.transform = `translate(${Math.round(x)}px, ${Math.round(room.y)}px)`;
  }
  for (const ant of [...layer.children]) {
    if (!placed.has(ant.dataset.host)) ant.remove();
  }
}

// When a run ends, its ants line up at a small anthill after the last line: the first climbing
// toward the door at the top, the rest waiting behind it. While the run goes on, or when it had
// no hosts, there is no anthill.
export function drawAnthill(container, antCount) {
  let hill = container.querySelector(":scope > .anthill");
  if (antCount === 0) {
    hill?.remove();
    return;
  }
  if (hill?.dataset.ants === String(antCount)) {
    if (hill !== container.lastElementChild) container.append(hill);
    return;
  }
  hill = hill ?? element("div", "anthill");
  hill.dataset.fixed = "";
  hill.dataset.ants  = String(antCount);
  hill.setAttribute("aria-hidden", "true");

  const scene = element("div", "anthill-scene");
  for (let slot = 0; slot < antCount; slot += 1) {
    const ant = element("span", slot === 0 ? "queued-ant climbing" : "queued-ant");
    ant.style.setProperty("--slot", String(slot));
    ant.append(element("span", "ant"));
    scene.append(ant);
  }
  scene.append(element("span", "mound"));
  hill.replaceChildren(scene);
  container.append(hill);
}
