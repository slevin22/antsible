// The single-host view. One host always runs in order, so this only grows at the bottom.

// =============================================================================
// Imports
// =============================================================================

import { element, setText, syncChildren } from "./dom.js";
import { createRow, updateRow }           from "./rows.js";
import { cellsOfHost, showsRow, state }   from "./state.js";


// =============================================================================
// Core logic
// =============================================================================

function createView() {
  const node = element("section", "solo");
  const head = element("div", "solo-head");
  const back = element("button", "", "← All hosts");
  back.dataset.back = "true";
  head.append(back, element("h2"));
  node.append(head, element("div", "rows"));
  return node;
}

export function renderSolo(container) {
  syncChildren(container, [`solo-${state.soloHost}`], createView, (node) => {
    const [head, rows] = node.children;
    const cells        = cellsOfHost(state.soloHost).filter(showsRow)
      .sort((a, b) => a.started - b.started);
    setText(head.lastElementChild, state.soloHost);
    syncChildren(rows, cells.map((cell) => cell.id), createRow, (row, id) => {
      const cell = state.cells.get(id);
      updateRow(row, cell, state.tasks.get(cell.task)?.name ?? "");
    });
  });
}
