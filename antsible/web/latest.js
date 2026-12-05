// The last line each host printed, in a fixed order. Ansible reports output when a task or loop
// item finishes, not while it runs.

// =============================================================================
// Imports
// =============================================================================

import { element, formatSeconds, hostButton, setText, syncChildren } from "./dom.js";
import { hostActivity, latestOutput, shownStatus }                   from "./logic.js";
import { setStatusShape, statusShape }                               from "./shapes.js";
import { cellsOfHost, currentPlay, hostMatches, passesFilters, serverNow, state, taskName }
  from "./state.js";


// =============================================================================
// Helpers
// =============================================================================

function nowText(host) {
  const { state: doing, cell } = hostActivity(cellsOfHost(host), state.run,
                                              { play: currentPlay(), now: serverNow(), cellsOfHost });
  if (doing === "running") return taskName(cell);
  return doing === "done" ? "finished" : doing;
}

function shownHosts() {
  return (currentPlay()?.hosts ?? []).filter((host) => hostMatches(host)
    && (!state.soloHost || host === state.soloHost)
    && (cellsOfHost(host).some(passesFilters) || !cellsOfHost(host).length));
}


// =============================================================================
// Core logic
// =============================================================================

function createLine(host) {
  const line   = element("div", "latest-line");
  const about  = element("div");
  const output = element("button", "output");
  output.append(statusShape(null), element("span"));
  about.append(hostButton(host), element("span", "muted grow cut"), element("span", "muted"));
  line.append(about, output);
  return line;
}

function updateLine(line, host) {
  const [about, output] = line.children;
  const [, now, from]   = about.children;
  const cell = latestOutput(cellsOfHost(host).filter(passesFilters));
  setText(now, nowText(host));
  now.title = now.textContent;
  setText(output.lastElementChild, cell?.latest ?? "no output yet");
  setStatusShape(output.firstElementChild, cell ? shownStatus(cell, state.run.outcome) : null);
  output.disabled = !cell;
  if (cell) output.dataset.line = cell.id;

  const age = cell ? formatSeconds(Math.max(0, serverNow() - cell.latestAt)) : "";
  setText(from, !cell ? "" : state.run.outcome === "running" ? `${taskName(cell)} · ${age} ago` : taskName(cell));
}

export function renderLatest(container) {
  syncChildren(container, shownHosts(), createLine, updateLine);
}
