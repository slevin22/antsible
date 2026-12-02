// Connects the page's parts: fetches updates, redraws, and responds to the viewer.

// =============================================================================
// Imports
// =============================================================================

import { detailNodes }                from "./detail.js";
import { element, setClass, setText } from "./dom.js";
import { renderLatest }               from "./latest.js";
import { STATUSES }                   from "./logic.js";
import { notePlaces, onScrollUp, scrollBehavior, scrollToEnd, slideFrom } from "./motion.js";
import { renderAttention, renderNow } from "./panels.js";
import { elapsed }                    from "./rows.js";
import { goToLogin, readSession, signOut } from "./session.js";
import { renderSolo }                 from "./solo.js";
import { allOpen, applyUpdate, resetRun, runPath, shownTaskIds, skippedTaskCount, state }
  from "./state.js";
import { renderTasks }                from "./tasks.js";


// =============================================================================
// Constants
// =============================================================================

const POLL_IDLE_MS    = 5000;
const SEARCH_DELAY_MS = 250;
const FILTER_STATUSES = STATUSES.filter((status) => status !== "interrupted");

const page = Object.fromEntries(
  ["brand", "sign-out", "run-picker", "run-state", "run-time", "log-link", "status-filter", "host-filter", "search",
   "show-skipped", "skipped-label", "toggle-all", "follow", "now", "attention", "attention-title", "main", "new-below", "detail", "message"]
    .map((id) => [id, document.getElementById(id)]));

const unseen   = new Set();
let runListKey = "";

// Whether the run was going at the last update. Finished runs open at the top, but a run that
// finishes while being followed is still followed to its last line.
let wasLive = false;

let liveRefresh = 800;


// =============================================================================
// Helpers
// =============================================================================

async function fetchJson(path) {
  const response = await fetch(path);
  if (response.status === 401) goToLogin();
  if (!response.ok) throw new Error(`${response.status} for ${path}`);
  return response.json();
}

function showMessage(text) {
  page.message.hidden = !text;
  setText(page.message, text ?? "");
}

function report(action) {
  return (...values) => Promise.resolve(action(...values)).catch((error) => showMessage(error.message));
}


// =============================================================================
// Keeping the reader's place
// =============================================================================

// The line at the top of the view, and where it sits, so it can be put back there after
// lines are inserted above it.
function readingPosition() {
  const top  = page.main.getBoundingClientRect().top;
  const line = [...page.main.querySelectorAll(".task, .solo .row")]
    .find((node) => node.getBoundingClientRect().bottom > top);
  return line ? { line, offset: line.getBoundingClientRect().top } : null;
}

function restorePosition(position) {
  if (!position?.line.isConnected) return;
  page.main.scrollTop += position.line.getBoundingClientRect().top - position.offset;
}

function updateNewBelow() {
  const bottom = page.main.getBoundingClientRect().bottom;
  for (const id of unseen) {
    const node = page.main.querySelector(`.task[data-key="${CSS.escape(id)}"]`);
    if (!node || node.getBoundingClientRect().top < bottom) unseen.delete(id);
  }
  page["new-below"].hidden = !unseen.size;
  setText(page["new-below"], `${unseen.size} new task${unseen.size === 1 ? "" : "s"} below ↓`);
}

function showFirstUnseen() {
  const [id] = unseen;
  page.main.querySelector(`.task[data-key="${CSS.escape(id)}"]`)
    ?.scrollIntoView({ block: "center", behavior: scrollBehavior() });
  updateNewBelow();
}


// =============================================================================
// Rendering
// =============================================================================

function renderHeader() {
  const outcome = state.run.outcome ?? "";
  setText(page["run-state"],  outcome);
  setClass(page["run-state"], `badge ${outcome}`);
  setClass(page.brand,        outcome === "running" ? "walking" : "");
  setText(page["run-time"],   elapsed(state.run, outcome));

  const showingTasks = state.view === "tasks" && !state.soloHost;
  page["toggle-all"].hidden = !showingTasks;
  setText(page["toggle-all"], allOpen() ? "Collapse all" : "Expand all");

  const skipped = skippedTaskCount();
  setText(page["skipped-label"], skipped ? `Show skipped (${skipped} task${skipped === 1 ? "" : "s"})`
                                         : "Show skipped");
  for (const button of document.querySelectorAll("[data-view]")) {
    button.setAttribute("aria-pressed", String(button.dataset.view === state.view));
  }
  for (const chip of page["status-filter"].children) {
    chip.setAttribute("aria-pressed", String(state.filters.statuses.has(chip.dataset.status)));
  }
}

function renderMain() {
  if (state.soloHost)                renderSolo(page.main);
  else if (state.view === "latest")  renderLatest(page.main);
  else                               renderTasks(page.main);
}

function isFollowing() {
  return page.follow.checked && (wasLive || state.run.outcome === "running");
}

function render() {
  const places   = notePlaces(page.main);
  const position = isFollowing() ? null : readingPosition();
  renderHeader();
  renderNow(page.now);
  renderAttention(page.attention, page["attention-title"]);
  renderMain();
  if (isFollowing()) scrollToEnd(page.main);
  else               restorePosition(position);
  slideFrom(page.main, places);
  updateNewBelow();
}

async function showDetail(cellId) {
  const detail = await fetchJson(runPath(`cells/${encodeURIComponent(cellId)}`));
  if (state.selected !== cellId) return;

  const opened = new Set([...page.detail.querySelectorAll("details[open] > summary")]
    .map((node) => node.textContent));
  const scroll = page.detail.scrollTop;
  page.detail.replaceChildren(...detailNodes(detail));
  for (const node of page.detail.querySelectorAll("details > summary")) {
    if (opened.has(node.textContent)) node.parentElement.open = true;
  }
  page.detail.hidden    = false;
  page.detail.scrollTop = scroll;
}

function closeDetail() {
  state.selected     = null;
  page.detail.hidden = true;
  page.detail.replaceChildren();
}


// =============================================================================
// Data
// =============================================================================

function openRun(runId) {
  resetRun(runId);
  unseen.clear();
  closeDetail();
  page.main.replaceChildren();
  page.main.scrollTop   = 0;
  wasLive               = false;
  page.search.value     = "";
  page["log-link"].href = `log.html#${encodeURIComponent(runId)}`;
  location.hash         = runId;
}

function noteNewTasks(update, isFirst) {
  if (isFirst) return;
  for (const task of update.tasks) unseen.add(task.id);
}

async function refreshRun() {
  const runId  = state.runId;
  const before = state.version;
  const update = await fetchJson(runPath(`state?since=${before}`));
  if (runId !== state.runId) return;

  noteNewTasks(update, before === 0);
  wasLive = state.run.outcome === "running";
  applyUpdate(update);
  if (update.version !== before && page.search.value.trim()) await runSearch();
  render();
  if (update.cells.some((cell) => cell.id === state.selected)) await showDetail(state.selected);
}

async function refreshRunList() {
  const runs = await fetchJson("api/runs");
  const key  = JSON.stringify(runs);
  if (key !== runListKey) {
    runListKey = key;
    page["run-picker"].replaceChildren(...runs.map((run) => {
      const when   = new Date(run.started * 1000).toLocaleString();
      const option = element("option", "", `${run.playbook} · ${when} · ${run.outcome}`);
      option.value = run.id;
      return option;
    }));
  }

  // Also covers a run whose folder was deleted while it was being viewed.
  if (runs.length && !runs.some((run) => run.id === state.runId)) {
    const wanted = decodeURIComponent(location.hash.slice(1));
    openRun(runs.some((run) => run.id === wanted) ? wanted : runs[0].id);
  }
  if (state.runId) page["run-picker"].value = state.runId;
}

async function runSearch() {
  const text = page.search.value.trim();
  state.filters.matches = text
    ? new Set(await fetchJson(runPath(`search?q=${encodeURIComponent(text)}`))) : null;
}

async function poll() {
  try {
    await refreshRunList();
    if (state.runId) await refreshRun();
    showMessage(null);
  } catch (error) {
    showMessage(`Cannot reach the viewer: ${error.message}`);
  }
  setTimeout(poll, state.run.outcome === "running" ? liveRefresh : POLL_IDLE_MS);
}


// =============================================================================
// Events
// =============================================================================

function selectCell(cellId) {
  state.selected = cellId;
  render();
  return showDetail(cellId);
}

function showView(view) {
  Object.assign(state, { view, soloHost: null });
  page.main.scrollTop = 0;
  render();
}

function toggleTask(taskId) {
  page.follow.checked = false;
  if (!state.open.delete(taskId)) state.open.add(taskId);
  render();
}

function toggleAll() {
  if (allOpen()) state.open.clear();
  else           for (const id of shownTaskIds()) state.open.add(id);
  render();
}

function showHost(host) {
  state.soloHost = host;
  page.main.scrollTop = 0;
  render();
}

function handleClick(event) {
  const target = event.target.closest("[data-cell], [data-task], [data-host], [data-back], [data-close], [data-view]");
  if (!target) return undefined;

  const { cell, task, host, back, close, view } = target.dataset;
  if (cell)  return selectCell(cell);
  if (task)  return toggleTask(task);
  if (host)  return showHost(host);
  if (back)  return showHost(null);
  if (view)  return showView(view);
  if (close) closeDetail();
  return render();
}

function connectFilters() {
  for (const status of FILTER_STATUSES) {
    const chip = element("button", status, status);
    chip.dataset.status = status;
    chip.addEventListener("click", () => {
      if (!state.filters.statuses.delete(status)) state.filters.statuses.add(status);
      render();
    });
    page["status-filter"].append(chip);
  }
  page["host-filter"].addEventListener("input", () => {
    state.filters.host = page["host-filter"].value.trim().toLowerCase();
    render();
  });
  page["show-skipped"].addEventListener("change", () => {
    state.filters.showSkipped = page["show-skipped"].checked;
    render();
  });

  let pending;
  page.search.addEventListener("input", () => {
    clearTimeout(pending);
    pending = setTimeout(report(async () => { await runSearch(); render(); }), SEARCH_DELAY_MS);
  });
}

function connectControls() {
  connectFilters();
  document.body.addEventListener("click", report(handleClick));
  page["toggle-all"].addEventListener("click", toggleAll);
  page.follow.addEventListener("change", render);
  onScrollUp(page.main, () => { page.follow.checked = false; });
  page["new-below"].addEventListener("click", showFirstUnseen);
  page.main.addEventListener("scroll", updateNewBelow);
  page["run-picker"].addEventListener("change", report(async () => {
    openRun(page["run-picker"].value);
    await refreshRun();
  }));
  new ResizeObserver(render).observe(page.main);
}


// =============================================================================
// Entry Point
// =============================================================================

async function start() {
  const { display, user } = await readSession();
  liveRefresh                  = display.refresh_ms;
  state.view                   = display.view;
  state.filters.showSkipped    = display.show_skipped;
  page["show-skipped"].checked = display.show_skipped;
  page.follow.checked          = display.follow;

  page["sign-out"].hidden = !user;
  page["sign-out"].title  = `Signed in as ${user}`;
  page["sign-out"].addEventListener("click", report(signOut));
  connectControls();
  poll();
}

start().catch((error) => showMessage(error.message));
