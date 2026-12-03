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
