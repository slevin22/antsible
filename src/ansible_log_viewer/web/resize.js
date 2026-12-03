// Drag handles between panels, so each person can give a panel more or less of the screen.
// A handle sits in the gap between two panels that are side by side (or one above the other),
// follows them when the layout changes, and hides when they are not next to each other. Sizes
// are remembered in this browser; double-clicking a handle forgets the size.

// =============================================================================
// Constants
// =============================================================================

const STORAGE  = "antsible-sizes";
const STEP_PX  = 16;
const HANDLE   = 8;
const OVERLAP  = 40;


// =============================================================================
// Helpers
// =============================================================================

function readSizes() {
  try {
    return JSON.parse(localStorage.getItem(STORAGE) ?? "{}");
  } catch {
    return {};
  }
}

function saveSize(name, value) {
  const sizes = readSizes();
  if (value === null) delete sizes[name];
  else sizes[name] = value;
  try {
    localStorage.setItem(STORAGE, JSON.stringify(sizes));
  } catch {
    // Kept for this page only.
  }
}

const clamp = (value, low, high) => Math.min(high, Math.max(low, value));

function shown(node) {
  return node.offsetParent !== null && node.getBoundingClientRect().width > 0;
}


// =============================================================================
// Core logic
// =============================================================================

// ``split`` describes one handle:
//   name     what the size is remembered as
//   first    the panel left of (or above) the handle; second, the one right of (or below) it
//   axis     "x" for side by side, "y" for one above the other
//   variable the custom property on ``host`` that holds the size
//   sizes    "first" or "second": which panel the property sizes. For "y", the property holds
//            the first panel's share as a fraction, and ``other`` the second's.
//   min, max limits in pixels (for "y", of the first panel's height)
//   label    what the handle resizes, for screen readers
//   skip     optional: true while the handle should not show (a folded panel, say)
export function makeResizable(host, splits) {
  const sizes = readSizes();
  const handles = splits.map((split) => {
    if (sizes[split.name] !== undefined) apply(split, sizes[split.name]);
    const handle = document.createElement("div");
    handle.className = `resize-handle ${split.axis === "x" ? "across" : "down"}`;
    handle.tabIndex  = 0;
    handle.setAttribute("role", "separator");
    handle.setAttribute("aria-orientation", split.axis === "x" ? "vertical" : "horizontal");
    handle.setAttribute("aria-label", `Resize ${split.label}`);
    handle.title = "Drag to resize; double-click to reset";
    host.append(handle);
    wire(handle, split);
    return [handle, split];
  });

  function apply(split, value) {
    if (split.axis === "x") {
      host.style.setProperty(split.variable, `${value}px`);
    } else {
      host.style.setProperty(split.variable, `${value}fr`);
      host.style.setProperty(split.other, `${1 - value}fr`);
    }
  }

  function current(split) {
    const a = split.first.getBoundingClientRect();
    const b = split.second.getBoundingClientRect();
    if (split.axis === "y") return a.height / (a.height + b.height);
    return split.sizes === "first" ? a.width : b.width;
  }

  function set(split, value) {
    let next = value;
    if (split.axis === "x") {
      next = clamp(value, split.min, split.max);
    } else {
      const total = split.first.getBoundingClientRect().height + split.second.getBoundingClientRect().height;
      next = clamp(value, split.min / total, 1 - split.min / total);
    }
    apply(split, next);
    saveSize(split.name, next);
    place();
  }

  function reset(split) {
    host.style.removeProperty(split.variable);
    if (split.other) host.style.removeProperty(split.other);
    saveSize(split.name, null);
    place();
  }

  function wire(handle, split) {
    handle.addEventListener("pointerdown", (event) => {
      event.preventDefault();
      handle.setPointerCapture(event.pointerId);
      const start = split.axis === "x" ? event.clientX : event.clientY;
      const from  = current(split);
      const total = split.first.getBoundingClientRect().height + split.second.getBoundingClientRect().height;
      document.body.classList.add("resizing");
      const move = (moved) => {
        const delta = (split.axis === "x" ? moved.clientX : moved.clientY) - start;
        if (split.axis === "y") set(split, from + delta / total);
        else set(split, split.sizes === "first" ? from + delta : from - delta);
      };
      const stop = () => {
        document.body.classList.remove("resizing");
        handle.removeEventListener("pointermove", move);
        handle.removeEventListener("pointerup", stop);
        handle.removeEventListener("pointercancel", stop);
      };
      handle.addEventListener("pointermove", move);
      handle.addEventListener("pointerup", stop);
      handle.addEventListener("pointercancel", stop);
    });
    handle.addEventListener("dblclick", () => reset(split));
    handle.addEventListener("keydown", (event) => {
      const back = split.axis === "x" ? "ArrowLeft" : "ArrowUp";
      const on   = split.axis === "x" ? "ArrowRight" : "ArrowDown";
      if (event.key !== back && event.key !== on) return;
      event.preventDefault();
      const sign = event.key === on ? 1 : -1;
      if (split.axis === "y") {
        const total = split.first.getBoundingClientRect().height + split.second.getBoundingClientRect().height;
        set(split, current(split) + sign * STEP_PX / total);
      } else {
        set(split, current(split) + (split.sizes === "first" ? sign : -sign) * STEP_PX);
      }
    });
  }

  // Put each handle in the gap between its panels, or hide it when they are not neighbours.
  function place() {
    const box = host.getBoundingClientRect();
    for (const [handle, split] of handles) {
      const a = split.first.getBoundingClientRect();
      const b = split.second.getBoundingClientRect();
      let ok = shown(split.first) && shown(split.second) && !split.skip?.();
      if (ok && split.axis === "x") {
        const top    = Math.max(a.top, b.top);
        const bottom = Math.min(a.bottom, b.bottom);
        ok = a.right <= b.left + 1 && bottom - top > OVERLAP;
        Object.assign(handle.style, { left: `${(a.right + b.left) / 2 - box.left - HANDLE / 2}px`,
                                      top: `${top - box.top}px`, height: `${bottom - top}px`, width: "" });
      } else if (ok) {
        const left  = Math.max(a.left, b.left);
        const right = Math.min(a.right, b.right);
        ok = a.bottom <= b.top + 1 && right - left > OVERLAP;
        Object.assign(handle.style, { top: `${(a.bottom + b.top) / 2 - box.top - HANDLE / 2}px`,
                                      left: `${left - box.left}px`, width: `${right - left}px`, height: "" });
      }
      handle.hidden = !ok;
    }
  }

  const watcher = new ResizeObserver(() => place());
  watcher.observe(host);
  for (const split of splits) {
    watcher.observe(split.first);
    watcher.observe(split.second);
  }
  new MutationObserver(() => place()).observe(document.body, { attributes: true, attributeFilter: ["data-folded", "data-map", "data-pane"] });
  place();
  return { place };
}

const folded = (area) => () => (document.body.dataset.folded ?? "").split(" ").includes(area);

// The run page: summary | log | map, or the map above the log when it is wide.
export function resizeRunPage(layout) {
  const [left, log, map] = ["left", "log-pane", "map"].map((id) => document.getElementById(id));
  return makeResizable(layout, [
    { name: "run-summary", first: left, second: log, axis: "x", variable: "--summary-chosen",
      sizes: "first", min: 220, max: 560, label: "the summary", skip: folded("summary") },
    { name: "run-map", first: log, second: map, axis: "x", variable: "--map-chosen",
      sizes: "second", min: 220, max: 720, label: "the task map", skip: folded("map") },
    { name: "run-map-rows", first: map, second: log, axis: "y", variable: "--map-rows",
      other: "--log-rows", sizes: "first", min: 120, label: "the task map", skip: folded("map") },
  ]);
}

// Pages with a list beside a detail panel: Launch, Keys, Projects and Config.
export function resizeSideList() {
  const frame = document.querySelector(".frame");
  const side  = frame?.querySelector(".side-list, #files-panel, #keys-panel");
  const other = side?.nextElementSibling;
  if (!frame || !side || !other) return null;
  return makeResizable(frame, [
    { name: `${document.body.className || "page"}-list`, first: side, second: other, axis: "x",
      variable: "--side-chosen", sizes: "first", min: 220, max: 640, label: "the list" },
  ]);
}
