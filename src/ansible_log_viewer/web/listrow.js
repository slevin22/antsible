// One row of a list on the left of a page: a mark, a name with a line under it, and something at
// the end, linking to the thing's own view. Every page's list draws its rows with this.

// =============================================================================
// Imports
// =============================================================================

import { element } from "./dom.js";


// =============================================================================
// Core logic
// =============================================================================

// ``mark`` is a node (a status shape, say) or null; ``end`` is text or a node. ``data`` becomes
// the row's data attributes, so the page can find it again; ``title`` is its tooltip.
export function listRow({ href, mark = null, name, detail = "", end = "", data = {}, mono = false, title = "", className = "" }) {
  const row = element(href === undefined ? "div" : "a", `home-run file-row${className ? ` ${className}` : ""}`);
  if (href !== undefined) row.href = href;
  for (const [key, value] of Object.entries(data)) row.dataset[key] = value;
  if (title) row.title = title;
  const text = element("span", "home-run-text");
  text.append(element("span", `home-run-name${mono ? " mono" : ""}`, name));
  if (detail) text.append(typeof detail === "string" ? element("span", "small muted", detail) : detail);
  const tail = typeof end === "string" ? element("span", "small muted", end) : end;
  row.append(mark ?? element("span"), text, tail);
  return row;
}

// Mark the row whose ``data-<key>`` equals ``value`` as the one shown.
export function markCurrent(container, key, value) {
  for (const row of container.querySelectorAll(`[data-${key}]`)) {
    row.setAttribute("aria-current", String(value !== null && value !== undefined && row.dataset[key] === value));
  }
}
