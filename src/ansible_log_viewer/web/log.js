// The full log page: every line of a run, in either order, kept current while it goes on.

// =============================================================================
// Imports
// =============================================================================

import { element, setText, syncChildren }       from "./dom.js";
import { createLine, fitNumbers, plainHeading, updateLine } from "./loglines.js";
import { drawNavbar }                           from "./navbar.js";
import { goToLogin }                            from "./session.js";


// =============================================================================
// Constants
// =============================================================================

const POLL_MS       = 2000;
const BOTTOM_MARGIN = 40;
const FILE_SUFFIX   = { playbook: "", arrival: "-as-it-happened" };

const runId = decodeURIComponent(location.hash.slice(1));
const page  = Object.fromEntries(["run-name", "back", "find", "found", "download", "note", "log", "message"]
  .map((id) => [id, document.getElementById(id)]));

let log = { order: "playbook", version: 0, sequence: [], groups: new Map() };


// =============================================================================
// Drawing
// =============================================================================

function readLines() {
  let number = 0;
  return log.sequence.map((id) => ({
    id,
    lines: (log.groups.get(id)?.lines ?? []).map(([text, kind, , status, output]) => {
      number += 1;
      return { text: kind === "heading" ? plainHeading(text) : text, kind, status, output, number };
    }),
  }));
}

function drawLine(node, line, wanted) {
  const heading = line.kind === "heading";
  const hit     = wanted && line.text.toLowerCase().includes(wanted);
  updateLine(node, { number: line.number, text: line.text, output: line.output, shape: line.status, status: line.status,
                     className: `${heading ? "heading" : ""} ${hit ? "hit" : ""}`.trim() });
}

// A reader at the bottom keeps following; anyone else stays where they are.
function draw() {
  const wanted   = page.find.value.trim().toLowerCase();
  const groups   = readLines();
  fitNumbers(page.log, groups.reduce((sum, group) => sum + group.lines.length, 0));
  const atBottom = page.log.scrollHeight - page.log.scrollTop - page.log.clientHeight < BOTTOM_MARGIN;
  const top      = page.log.scrollTop;

  syncChildren(page.log, groups.map((group) => group.id), () => element("section", "log-group"), (node, id) => {
    const { lines } = groups.find((group) => group.id === id);
    syncChildren(node, lines.map((_, index) => String(index)), () => createLine("div"),
                 (line, key) => drawLine(line, lines[Number(key)], wanted));
  });
  page.log.scrollTop = atBottom && top > 0 ? page.log.scrollHeight : top;

  const all  = groups.flatMap((group) => group.lines);
  const hits = all.filter((line) => line.text.toLowerCase().includes(wanted)).length;
  setText(page.note,  `${all.length} lines · secrets masked`);
  setText(page.found, wanted ? `${hits} matching line${hits === 1 ? "" : "s"}` : "");
}


// =============================================================================
// Data
// =============================================================================

async function refresh() {
  const asked    = log;
  const response = await fetch(`api/runs/${encodeURIComponent(runId)}/lines?order=${asked.order}&since=${asked.version}`);
  if (response.status === 401) goToLogin();
  if (!response.ok) throw new Error(`${response.status} for this run's log`);
  const update = await response.json();
  if (asked !== log) return;
  log.version  = update.version;
  log.sequence = update.order;
  for (const group of update.groups) log.groups.set(group.id, group);
  draw();
}

async function update() {
  try {
    await refresh();
    page.message.hidden = true;
  } catch (error) {
    page.message.hidden = false;
    setText(page.message, `Cannot load the log: ${error.message}. Trying again.`);
  }
}

function chooseOrder(order) {
  log = { order, version: 0, sequence: [], groups: new Map() };
  page.download.href     = `api/runs/${encodeURIComponent(runId)}/log?order=${order}`;
  page.download.download = `${runId}${FILE_SUFFIX[order]}.log`;
  for (const button of document.querySelectorAll("[data-order]")) {
    button.setAttribute("aria-pressed", String(button.dataset.order === order));
  }
  return update();
}

async function poll() {
  await update();
  setTimeout(poll, POLL_MS);
}

function findFirst() {
  draw();
  page.log.querySelector(".hit")?.scrollIntoView({ block: "center" });
}


// =============================================================================
// Entry Point
// =============================================================================

drawNavbar("runs");
if (runId) {
  page.back.href = `run.html${location.search}#${encodeURIComponent(runId)}`;
  setText(page["run-name"], runId);
  for (const button of document.querySelectorAll("[data-order]")) {
    button.addEventListener("click", () => chooseOrder(button.dataset.order));
  }
  page.find.addEventListener("input", findFirst);
  window.addEventListener("hashchange", () => location.reload());
  chooseOrder("playbook").then(() => setTimeout(poll, POLL_MS));
} else {
  setText(page["run-name"], "No run chosen");
  setText(page.note, "Open a run first; the Log button then shows its log.");
}
