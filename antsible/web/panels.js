// The panel engine: on any page, every panel can be resized against its neighbour and swapped
// with another panel of the same group, and each person's sizes and order are kept in their
// preferences file (so they follow them from browser to browser, and can be edited by hand).
//
// It finds the panels itself: the children of the page frame, of grids such as Home's, and of
// columns such as the run page's summary. A handle sits in each gap between neighbours; a grip
// in each panel's corner drags it onto another panel to swap them. Double-click a handle to
// forget that size; Settings resets everything.

// =============================================================================
// Imports
// =============================================================================

import { startPhoneTabs } from "./phone.js";
import { send }           from "./session.js";


// =============================================================================
// Constants
// =============================================================================

const STEP_PX  = 16;
const HANDLE   = 8;
const OVERLAP  = 40;
const MIN_PX   = 160;
const SAVE_MS  = 600;
const GROUPS   = ".frame, .home-grid, #left";
const SKIPPED  = ".slim-bar, .resize-handle, .pane-switch, .phone-tabs, .skip-link, script";

let layouts = {};
let saving  = null;


// =============================================================================
// Keeping layouts
// =============================================================================

async function readLayouts() {
  try {
    const response = await fetch("api/preferences");
    layouts = response.ok ? (await response.json()).panels ?? {} : {};
  } catch {
    layouts = {};
  }
}

function keep(page, change) {
  layouts[page] = change(structuredClone(layouts[page] ?? {}));
  clearTimeout(saving);
  saving = setTimeout(() => send("api/preferences/panels", { panels: layouts }).catch(() => {}), SAVE_MS);
}

// Forget every panel size and order, on every page.
export async function resetPanels() {
  layouts = {};
  return send("api/preferences/panels", { panels: {} });
}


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

const clamp  = (value, low, high) => Math.min(high, Math.max(low, value));
const shown  = (node) => node.offsetParent !== null && node.getBoundingClientRect().width > 0;
const keyOf  = (node, index) => node.id || node.dataset.panel || `panel-${index}`;

function slotsOf(group) {
  return [...group.children].filter((child) => !child.matches(SKIPPED)
    && (child.matches(".panel") || child.querySelector(".panel")));
}

function directionOf(group) {
  const style = getComputedStyle(group);
  if (style.display === "grid") return "grid";
  return style.flexDirection.startsWith("column") ? "y" : "x";
}

function groupKey(group) {
  return group.id || [...group.classList].find((name) => name !== "panel") || group.tagName.toLowerCase();
}


// =============================================================================
// Handles
// =============================================================================

function makeHandle(host, label, axis) {
  const handle = document.createElement("div");
  handle.className = `resize-handle ${axis === "x" ? "across" : "down"}`;
  handle.tabIndex  = 0;
  handle.setAttribute("role", "separator");
  handle.setAttribute("aria-orientation", axis === "x" ? "vertical" : "horizontal");
  handle.setAttribute("aria-label", `Resize ${label}`);
  handle.title = "Drag to resize; double-click to reset";
  host.append(handle);
  return handle;
}

// ``split`` has: axis, get() (a number), set(value), reset(), step (keyboard change), and
// place(handle) to put the handle in its gap (false when the panels are not neighbours).
function wire(handle, split) {
  handle.addEventListener("pointerdown", (event) => {
    event.preventDefault();
    capture(handle, event);
    const start = split.axis === "x" ? event.clientX : event.clientY;
    const from  = split.get();
    document.body.classList.add("resizing");
    const move  = (next) => split.set(from + split.scale(((split.axis === "x" ? next.clientX : next.clientY) - start)));
    const stop  = () => {
      document.body.classList.remove("resizing");
      handle.removeEventListener("pointermove", move);
      handle.removeEventListener("pointerup", stop);
    };
    handle.addEventListener("pointermove", move);
    handle.addEventListener("pointerup", stop);
  });
  handle.addEventListener("dblclick", () => split.reset());
  handle.addEventListener("keydown", (event) => {
    const keys = split.axis === "x" ? ["ArrowLeft", "ArrowRight"] : ["ArrowUp", "ArrowDown"];
    if (!keys.includes(event.key)) return;
    event.preventDefault();
    split.set(split.get() + split.scale(event.key === keys[1] ? STEP_PX : -STEP_PX));
  });
}

function placeBetween(handle, host, first, second, axis) {
  const box = host.getBoundingClientRect();
  const a = first.getBoundingClientRect();
  const b = second.getBoundingClientRect();
  if (!shown(first) || !shown(second)) return false;
  if (axis === "x") {
    const top = Math.max(a.top, b.top), bottom = Math.min(a.bottom, b.bottom);
    if (a.right > b.left + 1 || bottom - top < OVERLAP) return false;
    Object.assign(handle.style, { left: `${(a.right + b.left) / 2 - box.left - HANDLE / 2}px`,
                                  top: `${top - box.top}px`, height: `${bottom - top}px`, width: "" });
  } else {
    const left = Math.max(a.left, b.left), right = Math.min(a.right, b.right);
    if (a.bottom > b.top + 1 || right - left < OVERLAP) return false;
    Object.assign(handle.style, { top: `${(a.bottom + b.top) / 2 - box.top - HANDLE / 2}px`,
                                  left: `${left - box.left}px`, width: `${right - left}px`, height: "" });
  }
  return true;
}


// =============================================================================
// Splits for flex rows and columns, and two-track grids
// =============================================================================

// Whether a panel grows into the room its row leaves, by its own stylesheet (not by a size
// given it here before).
function growsByItself(node) {
  const given = node.style.flex;
  node.style.flex = "";
  const grows = parseFloat(getComputedStyle(node).flexGrow) > 0;
  node.style.flex = given;
  return grows;
}

// The handle between two panels in a row gives one of them a size; it is the one that does not
// grow by itself, so the one that does takes up whatever is left. Sizing the growing one instead
// would leave its neighbour at its own width, sliding along with the handle and leaving empty
// room at the end of the row.
function flexSplit(page, host, group, first, second, axis, saved) {
  const sized = growsByItself(first) && !growsByItself(second) ? second : first;
  const other = sized === first ? second : first;
  const name  = `${groupKey(group)}:${keyOf(sized)}`;
  const along = axis === "x" ? "width" : "height";
  const measure = (node) => node.getBoundingClientRect()[along];
  const size = (value) => { sized.style.flex = `0 0 ${value}px`; };
  // A size kept for the growing panel (by a page before this rule) would hold it still.
  if (saved.sizes?.[`${groupKey(group)}:${keyOf(other)}`] && growsByItself(other)) other.style.flex = "";
  if (saved.sizes?.[name]) size(saved.sizes[name]);
  return {
    // Dragging moves the line between the two, so it is the first panel's size that is read
    // and set; the sized one gets what that leaves.
    axis, scale: (pixels) => pixels,
    get: () => measure(first),
    set(value) {
      const room = group.getBoundingClientRect()[along];
      const most = Math.max(MIN_PX, room - MIN_PX - 2 * HANDLE);
      const wanted = sized === first ? value : measure(first) + measure(second) - value;
      const next = Math.round(clamp(wanted, MIN_PX, most));
      size(next);
      keep(page, (layout) => ({ ...layout, sizes: { ...layout.sizes, [name]: next } }));
    },
    reset() {
      sized.style.flex = "";
      keep(page, (layout) => {
        delete layout.sizes?.[name];
        return layout;
      });
    },
    place: (handle) => placeBetween(handle, host, first, second, axis),
    label: "these panels",
  };
}

// A row always fills its width: when none of the panels it shows grows by itself (the one that
// did is hidden, say, while its neighbour keeps the size it had beside it), one of them grows
// into the room left, keeping its size as where it starts: the one showing a table, which has
// the most use for width, or else the last one shown.
function fillRow(slots) {
  for (const slot of slots) {
    if (!slot.dataset.filling) continue;
    slot.style.flexGrow = "";
    delete slot.dataset.filling;
  }
  const shown = slots.filter((slot) => getComputedStyle(slot).display !== "none");
  if (!shown.length || shown.some((slot) => parseFloat(getComputedStyle(slot).flexGrow) > 0)) return;
  const tabled = shown.find((slot) => [...slot.querySelectorAll("table")].some((table) => table.offsetParent !== null));
  const filler = tabled ?? shown.at(-1);
  filler.style.flexGrow = "1";
  filler.dataset.filling = "1";
}

function gridSplit(page, host, group, axis, saved) {
  const property = axis === "x" ? "gridTemplateColumns" : "gridTemplateRows";
  const name = `${groupKey(group)}:${axis === "x" ? "columns" : "rows"}`;
  const apply = (share) => { group.style[property] = `minmax(0, ${share}fr) minmax(0, ${1 - share}fr)`; };
  const tracks = () => getComputedStyle(group)[property].split(" ").map(parseFloat);
  if (saved.sizes?.[name]) apply(saved.sizes[name]);
  return {
    axis,
    scale(pixels) {
      const [a, b] = tracks();
      return pixels / (a + b);
    },
    get() {
      const [a, b] = tracks();
      return a / (a + b);
    },
    set(value) {
      const share = Math.round(clamp(value, 0.15, 0.85) * 1000) / 1000;
      apply(share);
      keep(page, (layout) => ({ ...layout, sizes: { ...layout.sizes, [name]: share } }));
    },
    reset() {
      group.style[property] = "";
      keep(page, (layout) => {
        delete layout.sizes?.[name];
        return layout;
      });
    },
    place(handle) {
      const found = tracks();
      if (found.length !== 2 || !shown(group)) return false;
      const box  = host.getBoundingClientRect();
      const area = group.getBoundingClientRect();
      const gap  = parseFloat(getComputedStyle(group)[axis === "x" ? "columnGap" : "rowGap"]) || 0;
      if (axis === "x") {
        Object.assign(handle.style, { left: `${area.left - box.left + found[0] + gap / 2 - HANDLE / 2}px`,
                                      top: `${area.top - box.top}px`, height: `${area.height}px`, width: "" });
      } else {
        Object.assign(handle.style, { top: `${area.top - box.top + found[0] + gap / 2 - HANDLE / 2}px`,
                                      left: `${area.left - box.left}px`, width: `${area.width}px`, height: "" });
      }
      return true;
    },
    label: axis === "x" ? "the columns" : "the rows",
  };
}


// =============================================================================
// Swapping
// =============================================================================

function orderOf(group, slots, saved) {
  const key = groupKey(group);
  const wanted = saved.order?.[key];
  const keys = slots.map(keyOf);
  if (!wanted || wanted.length !== keys.length || !wanted.every((item) => keys.includes(item))) return keys;
  return wanted;
}

function applyOrder(slots, order) {
  slots.forEach((slot, index) => { slot.style.order = String(order.indexOf(keyOf(slot, index))); });
}

function labelOf(slot, key) {
  return slot.getAttribute("aria-label") ?? slot.querySelector("h1, h2")?.textContent?.trim() ?? key;
}

function addGrips(page, group, slots, saved, refresh, direction) {
  let order = orderOf(group, slots, saved);
  applyOrder(slots, order);
  const swapped = (base, a, b) => {
    const next = [...base];
    const i = next.indexOf(a), j = next.indexOf(b);
    if (i >= 0 && j >= 0) [next[i], next[j]] = [next[j], next[i]];
    return next;
  };
  const swap = (a, b) => {
    if (a === b) return;
    order = swapped(order, a, b);
    applyOrder(slots, order);
    keep(page, (layout) => ({ ...layout, order: { ...layout.order, [groupKey(group)]: order } }));
    refresh();
  };
  const folded = new Set(saved.collapsed?.[groupKey(group)] ?? []);
  // While a panel is folded, the others take its room: panels of a fixed size grow in
  // proportion to their sizes; in a grid, a row whose panels are all folded gives its height
  // to the others.
  const spread = () => {
    const panels = slots.filter((slot) => slot.matches(".panel"));
    const any = panels.some((slot) => slot.classList.contains("panel-collapsed"));
    if (direction === "grid") {
      if (!("rows" in group.dataset)) group.dataset.rows = group.style.gridTemplateRows;
      // One column: each panel is as tall as it needs, so a folded one simply shrinks.
      const columns = getComputedStyle(group).gridTemplateColumns.split(" ").filter(Boolean).length;
      if (!any || columns < 2) {
        group.style.gridTemplateRows = group.dataset.rows;
        return;
      }
      const rows = new Map();
      for (const slot of panels) {
        const top = Math.round(slot.offsetTop);
        rows.set(top, [...(rows.get(top) ?? []), slot]);
      }
      group.style.gridTemplateRows = [...rows.keys()].sort((a, b) => a - b)
        .map((top) => (rows.get(top).every((slot) => slot.classList.contains("panel-collapsed")) ? "auto" : "minmax(0, 1fr)"))
        .join(" ");
      return;
    }
    // Each open panel grows by its share: its size before, as its weight.
    const axis = direction === "x" ? "width" : "height";
    const open = panels.filter((slot) => !slot.classList.contains("panel-collapsed"));
    for (const slot of open) {
      if (any) {
        if (!("flexWas" in slot.dataset)) slot.dataset.flexWas = slot.style.flex;
        slot.dataset.weight ??= String(Math.max(1, Math.round(slot.getBoundingClientRect()[axis])));
        slot.style.flex = `${slot.dataset.weight} 1 0px`;
      } else if ("flexWas" in slot.dataset) {
        slot.style.flex = slot.dataset.flexWas;
        delete slot.dataset.flexWas;
        delete slot.dataset.weight;
      }
    }
  };
  const fold = (slot, key, on) => {
    // Each open panel's size, measured before anything folds, is its share of freed room.
    if (on && direction !== "grid") {
      const axis = direction === "x" ? "width" : "height";
      for (const other of slots) {
        if (other === slot || !other.matches(".panel") || other.classList.contains("panel-collapsed")) continue;
        if (!("weight" in other.dataset)) other.dataset.weight = String(Math.max(1, Math.round(other.getBoundingClientRect()[axis])));
      }
    }
    slot.classList.toggle("panel-collapsed", on);
    slot.classList.toggle("fold-down", direction !== "x");
    slot.dataset.label = labelOf(slot, key);
    if (on) {
      delete slot.dataset.flexWas;
      delete slot.dataset.weight;
    }
    if (direction !== "grid") {
      if (on) slot.style.flex = "0 0 40px";
      else slot.style.flex = saved.sizes?.[`${groupKey(group)}:${key}`] ? `0 0 ${saved.sizes[`${groupKey(group)}:${key}`]}px` : "";
    }
    spread();
    refresh();
  };

  for (const [index, slot] of slots.entries()) {
    if (!slot.matches(".panel")) continue;
    const key   = keyOf(slot, index);
    const label = labelOf(slot, key);
    const tools = document.createElement("div");
    tools.className = "panel-tools";
    const grip = document.createElement("button");
    grip.type = "button";
    grip.className = "panel-grip";
    grip.setAttribute("aria-label", `Move the ${label} panel; arrow keys swap it with a neighbour`);
    grip.title = "Drag onto another panel to swap them";
    tools.append(grip);

    {
      const toggle = document.createElement("button");
      toggle.type = "button";
      toggle.className = "panel-fold";
      const draw = () => {
        const on = slot.classList.contains("panel-collapsed");
        toggle.setAttribute("aria-label", `${on ? "Open" : "Fold"} the ${label} panel`);
        toggle.setAttribute("aria-expanded", String(!on));
        toggle.title = on ? "Open this panel" : "Fold this panel away";
      };
      toggle.addEventListener("click", () => {
        const on = !slot.classList.contains("panel-collapsed");
        fold(slot, key, on);
        if (on) folded.add(key);
        else folded.delete(key);
        keep(page, (layout) => ({ ...layout, collapsed: { ...layout.collapsed, [groupKey(group)]: [...folded] } }));
        draw();
      });
      if (folded.has(key)) fold(slot, key, true);
      draw();
      tools.append(toggle);
    }

    // Dragging shows where the panel would go: a label follows the pointer, the panel under it
    // lights up, and the two trade places until the panel is dropped or taken back.
    grip.addEventListener("pointerdown", (event) => {
      event.preventDefault();
      capture(grip, event);
      document.body.classList.add("moving-panel");
      slot.classList.add("panel-moving");
      const ghost = document.createElement("div");
      ghost.className = "panel-ghost";
      ghost.textContent = label;
      document.body.append(ghost);
      let target = null;
      const under = (at) => document.elementsFromPoint(at.clientX, at.clientY)
        .map((node) => slots.find((other) => other === node || other.contains(node)))
        .find((other) => other && other !== slot && !other.contains(ghost)) ?? null;
      const move = (next) => {
        Object.assign(ghost.style, { left: `${next.clientX + 12}px`, top: `${next.clientY + 12}px` });
        const found = under(next);
        if (found === null) return;
        target?.classList.remove("panel-drop-target");
        if (found === target) {
          // The previewed panel now sits where this one started: pointing there again puts
          // everything back, so nothing moves unless the panel is dropped on another.
          target = null;
          applyOrder(slots, order);
        } else {
          target = found;
          target.classList.add("panel-drop-target");
          applyOrder(slots, swapped(order, key, keyOf(target, slots.indexOf(target))));
        }
        refresh();
      };
      const up = () => {
        grip.removeEventListener("pointermove", move);
        grip.removeEventListener("pointerup", up);
        grip.removeEventListener("pointercancel", cancel);
        ghost.remove();
        document.body.classList.remove("moving-panel");
        slot.classList.remove("panel-moving");
        target?.classList.remove("panel-drop-target");
        if (target) swap(key, keyOf(target, slots.indexOf(target)));
        else applyOrder(slots, order);
        refresh();
      };
      const cancel = () => {
        target = null;
        up();
      };
      grip.addEventListener("pointermove", move);
      grip.addEventListener("pointerup", up);
      grip.addEventListener("pointercancel", cancel);
    });
    grip.addEventListener("keydown", (event) => {
      if (!["ArrowLeft", "ArrowUp", "ArrowRight", "ArrowDown"].includes(event.key)) return;
      event.preventDefault();
      const here = order.indexOf(key);
      const next = here + (["ArrowLeft", "ArrowUp"].includes(event.key) ? -1 : 1);
      if (next >= 0 && next < order.length) swap(key, order[next]);
      grip.focus();
    });
    slot.append(tools);
  }
}


// =============================================================================
// Core logic
// =============================================================================

// Find the page's panels and give them handles and grips. ``extra`` adds splits a page knows
// better than the engine (the run page's grid). Returns { place } to call after layout changes.
export async function startPanels(page, extra = () => []) {
  await readLayouts();
  const saved = layouts[page] ?? {};
  const host  = document.querySelector(".frame") ?? document.body;
  const pairs = [];
  // Handles are made after the grips, so a redraw asked for while starting waits for them.
  let handles   = [];
  // Every row of panels, to keep filling its width whatever is shown (fillRow).
  const rows    = [];
  const refresh = () => place();
  for (const group of document.querySelectorAll(GROUPS)) {
    const slots = slotsOf(group);
    if (slots.length < 2) continue;
    const direction = directionOf(group);
    if (direction === "grid") {
      for (const axis of ["x", "y"]) pairs.push(gridSplit(page, host, group, axis, saved));
    } else {
      rows.push(slots);
      for (let index = 0; index + 1 < slots.length; index += 1) {
        pairs.push(flexSplit(page, host, group, slots[index], slots[index + 1], direction, saved));
      }
    }
    addGrips(page, group, slots, saved, refresh, direction);
  }
  pairs.push(...extra({ keep: (change) => keep(page, change), saved }));
  handles = pairs.map((split) => {
    const handle = makeHandle(host, split.label, split.axis);
    wire(handle, split);
    return [handle, split];
  });

  function place() {
    for (const slots of rows) fillRow(slots);
    for (const [handle, split] of handles) handle.hidden = split.skip?.() || !split.place(handle);
  }
  const watcher = new ResizeObserver(place);
  watcher.observe(host);
  for (const node of document.querySelectorAll(".panel")) watcher.observe(node);
  new MutationObserver(place).observe(document.body, { attributes: true, attributeFilter: ["data-folded", "data-map", "data-place", "data-pane"] });
  place();
  startPhoneTabs();
  return { place };
}

// The run page's grid, whose columns are set by custom properties on its layout.
export function runPageSplits(layout) {
  const [left, log, map] = ["left", "log-pane", "map"].map((id) => document.getElementById(id));
  const folded = (area) => () => (document.body.dataset.folded ?? "").split(" ").includes(area);
  return ({ keep: store, saved }) => {
    const variable = (name, property, first, second, sizes, min, max, label, skip) => {
      const apply = (value) => layout.style.setProperty(property, `${value}px`);
      if (saved.sizes?.[name]) apply(saved.sizes[name]);
      return {
        axis: "x", scale: (pixels) => (sizes === "first" ? pixels : -pixels), label, skip,
        get: () => (sizes === "first" ? first : second).getBoundingClientRect().width,
        set(value) {
          const next = Math.round(clamp(value, min, max));
          apply(next);
          store((stored) => ({ ...stored, sizes: { ...stored.sizes, [name]: next } }));
        },
        reset() {
          layout.style.removeProperty(property);
          store((stored) => {
            delete stored.sizes?.[name];
            return stored;
          });
        },
        place: (handle) => placeBetween(handle, layout.closest(".frame"), first, second, "x"),
      };
    };
    const rows = {
      axis: "y", label: "the task map", skip: folded("map"),
      scale: (pixels) => pixels / (map.getBoundingClientRect().height + log.getBoundingClientRect().height),
      get: () => map.getBoundingClientRect().height / (map.getBoundingClientRect().height + log.getBoundingClientRect().height),
      set(value) {
        const share = Math.round(clamp(value, 0.15, 0.85) * 1000) / 1000;
        layout.style.setProperty("--map-rows", `${share}fr`);
        layout.style.setProperty("--log-rows", `${1 - share}fr`);
        store((stored) => ({ ...stored, sizes: { ...stored.sizes, "layout:map-rows": share } }));
      },
      reset() {
        layout.style.removeProperty("--map-rows");
        layout.style.removeProperty("--log-rows");
        store((stored) => {
          delete stored.sizes?.["layout:map-rows"];
          return stored;
        });
      },
      place: (handle) => placeBetween(handle, layout.closest(".frame"), map, log, "y"),
    };
    if (saved.sizes?.["layout:map-rows"]) rows.set(saved.sizes["layout:map-rows"]);
    return [
      variable("layout:summary", "--summary-chosen", left, log, "first", 220, 560, "the summary", folded("summary")),
      variable("layout:map", "--map-chosen", log, map, "second", 220, 720, "the task map", folded("map")),
      rows,
    ];
  };
}
