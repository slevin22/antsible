// The log page: a run as plain text, in either order, kept current while the run goes on.

// =============================================================================
// Imports
// =============================================================================

import { setText }   from "./dom.js";
import { goToLogin } from "./session.js";


// =============================================================================
// Constants
// =============================================================================

const POLL_MS       = 2000;
const BOTTOM_MARGIN = 40;
const FILE_SUFFIX   = { playbook: "", arrival: "-as-it-happened" };

const runId = decodeURIComponent(location.hash.slice(1));
const page  = Object.fromEntries(["viewer-link", "run-name", "download", "main", "log", "message"]
  .map((id) => [id, document.getElementById(id)]));

let order = "playbook";


// =============================================================================
// Core logic
// =============================================================================

function logPath() {
  return `api/runs/${encodeURIComponent(runId)}/log?order=${order}`;
}

// A reader at the bottom keeps following; anyone else stays where they are.
function showText(text) {
  const { main } = page;
  const atBottom = main.scrollHeight - main.scrollTop - main.clientHeight < BOTTOM_MARGIN;
  const top      = main.scrollTop;
  setText(page.log, text);
  main.scrollTop = atBottom && top > 0 ? main.scrollHeight : top;
}

async function refresh() {
  const wanted   = order;
  const response = await fetch(logPath());
  if (response.status === 401) goToLogin();
  if (!response.ok) throw new Error(`${response.status} for this run's log`);
  const text = await response.text();
  if (wanted === order) showText(text);
}

async function update() {
  try {
    await refresh();
    page.message.hidden = true;
  } catch (error) {
    page.message.hidden = false;
    setText(page.message, `Cannot load the log: ${error.message}`);
  }
}

function chooseOrder(name) {
  order = name;
  page.download.href     = logPath();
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


// =============================================================================
// Entry Point
// =============================================================================

setText(page["run-name"], runId);
page["viewer-link"].href = `./#${encodeURIComponent(runId)}`;
for (const button of document.querySelectorAll("[data-order]")) {
  button.addEventListener("click", () => chooseOrder(button.dataset.order));
}
window.addEventListener("hashchange", () => location.reload());
chooseOrder(order).then(() => setTimeout(poll, POLL_MS));
