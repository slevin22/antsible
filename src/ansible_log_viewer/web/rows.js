// One host's result as a line of text, shared by the task list and the single-host view.

// =============================================================================
// Imports
// =============================================================================

import { element, formatSeconds, setClass, setText } from "./dom.js";
import { shownStatus }                               from "./logic.js";
import { serverNow, state }                          from "./state.js";


// =============================================================================
// Helpers
// =============================================================================

export function elapsed(item, outcome) {
  if (!item?.started) return "";
  if (item.ended)     return formatSeconds(item.ended - item.started);
  return outcome === "running" ? formatSeconds(Math.max(0, serverNow() - item.started)) : "";
}

function notes(cell) {
  return [cell.items   ? `${cell.items} items`     : "",
          cell.retries ? `${cell.retries} retries` : "",
          cell.summary].filter(Boolean).join(" · ");
}


// =============================================================================
// Core logic
// =============================================================================

export function createRow(cellId) {
  const row = element("button", "row");
  row.dataset.cell = cellId;
  row.append(element("span"), element("span", "label"), element("span", "time"),
             element("span", "summary"));
  return row;
}

export function updateRow(row, cell, label) {
  const [status, name, time, summary] = row.children;
  const shown = shownStatus(cell, state.run.outcome);
  setClass(row,     cell.id === state.selected ? "row selected" : "row");
  setClass(status,  shown);
  setText(status,   shown);
  setText(name,     label);
  setText(time,     elapsed(cell, state.run.outcome));
  setText(summary,  notes(cell));
}
