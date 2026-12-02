// The latest-output view: one line per host, in a fixed order, holding the last thing it
// printed. Ansible reports output when a task or loop item finishes, not while it runs.

// =============================================================================
// Imports
// =============================================================================

import { element, flash, formatSeconds, hostButton, setClass, setText, syncChildren }
  from "./dom.js";
import { hostActivity, latestOutput, shownStatus }                       from "./logic.js";
import { cellsOfHost, currentPlay, hostMatches, passesFilters, serverNow, state }
  from "./state.js";


// =============================================================================
// Helpers
// =============================================================================

function taskName(cell) {
  return state.tasks.get(cell?.task)?.name ?? "";
}

function nowText(host) {
  const { state: doing, cell } = hostActivity(cellsOfHost(host), state.run);
  if (doing === "running") return taskName(cell);
  return doing === "done" ? "finished" : doing;
}

function shownHosts() {
  return (currentPlay()?.hosts ?? []).filter((host) => hostMatches(host)
    && (cellsOfHost(host).some(passesFilters) || !cellsOfHost(host).length));
}


// =============================================================================
// Core logic
// =============================================================================

function createLine(host) {
  const line = element("div", "latest-line");
  line.append(hostButton(host), element("span", "now"), element("button", "output"),
              element("span", "from"));
  return line;
}

function updateLine(line, host) {
  const [, now, output, from] = line.children;
  const cell   = latestOutput(cellsOfHost(host).filter(passesFilters));
  const before = output.textContent;
  setText(now, nowText(host));
  setText(output, cell?.latest ?? "");
  setClass(output, cell ? `output ${shownStatus(cell, state.run.outcome)}` : "output");
  output.disabled = !cell;
  if (!cell) {
    setText(from, "");
    return;
  }

  output.dataset.cell = cell.id;
  output.title        = cell.latest;
  const age = formatSeconds(Math.max(0, serverNow() - cell.latestAt));
  setText(from, state.run.outcome === "running" ? `${taskName(cell)} · ${age} ago` : taskName(cell));
  if (before && before !== cell.latest) flash(output);
}

export function renderLatest(container) {
  syncChildren(container, ["latest"], () => element("section", "latest"), (section) =>
    syncChildren(section, shownHosts(), createLine, updateLine));
}
