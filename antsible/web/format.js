// How times are written.

// =============================================================================
// Imports
// =============================================================================

import { element, formatSeconds } from "./dom.js";
import { serverNow, state } from "./state.js";


// =============================================================================
// Core logic
// =============================================================================

export function elapsed(item) {
  if (!item?.started) return "";
  if (item.ended)     return formatSeconds(item.ended - item.started);
  return state.run.outcome === "running" ? formatSeconds(Math.max(0, serverNow() - item.started)) : "";
}

// A file size in words: 812 B, 3.4 KiB, 120 MiB.
export function sizeText(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  const units = ["KiB", "MiB", "GiB"];
  let value = bytes / 1024;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value.toFixed(value < 10 ? 1 : 0)} ${units[unit]}`;
}

// A count and its word: "1 host", "3 hosts", "2 inventories" (with ``many`` given).
export function plural(count, word, many = `${word}s`) {
  return `${count} ${count === 1 ? word : many}`;
}

// Every date on every page is written one of these ways: "Dec 3, 12:29 PM" (with the year when
// it is not this one), "Thu, Dec 3, 12:29 PM" for days ahead, and with seconds on run pages.
const DATE_STYLES = {
  short: { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" },
  day  : { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" },
  exact: { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", second: "2-digit" },
};

// A time in the reader's own zone, in one of the styles above; ``never`` when there is none.
// ``value`` is an ISO text, a Date, or seconds since 1970 (as the server sends run times).
export function dateText(value, style = "short", never = "never") {
  if (value === null || value === undefined || value === "") return never;
  const date  = typeof value === "number" ? new Date(value * 1000) : new Date(value);
  const shape = { ...(DATE_STYLES[style] ?? DATE_STYLES.short) };
  if (date.getFullYear() !== new Date().getFullYear()) shape.year = "numeric";
  return date.toLocaleString([], shape);
}

// The exact moment, to the second, with the zone it is told in: what a time's tooltip says.
export function exactTime(value) {
  if (value === null || value === undefined || value === "") return "";
  const date = typeof value === "number" ? new Date(value * 1000) : new Date(value);
  return date.toLocaleString([], { weekday: "short", year: "numeric", month: "short", day: "numeric",
                                   hour: "2-digit", minute: "2-digit", second: "2-digit", timeZoneName: "short" });
}

// A time as an element: its words (``text``, or the date in ``style``), the moment itself for
// programs (datetime), and the exact time and zone on hover or focus. Every time on every page
// is shown through this, so every one answers "when exactly, and in which zone?".
export function timeNode(value, { style = "short", text = null, never = "never" } = {}) {
  const node = element("time", "", text ?? dateText(value, style, never));
  if (value === null || value === undefined || value === "") return node;
  const date = typeof value === "number" ? new Date(value * 1000) : new Date(value);
  if (Number.isNaN(date.getTime())) return node;
  node.dateTime = date.toISOString();
  node.title    = exactTime(value);
  node.tabIndex = 0;
  return node;
}
