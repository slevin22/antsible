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
