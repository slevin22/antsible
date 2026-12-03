// How times are written.

// =============================================================================
// Imports
// =============================================================================

import { formatSeconds }    from "./dom.js";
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

const DATE_STYLES = {
  short: { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" },
  year : { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" },
  day  : { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" },
  exact: { dateStyle: "short", timeStyle: "medium" },
};

// A time in the reader's own zone, in one of a few styles; ``never`` when there is none.
export function dateText(iso, style = "short", never = "never") {
  return iso ? new Date(iso).toLocaleString([], DATE_STYLES[style]) : never;
}
