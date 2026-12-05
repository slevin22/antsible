// Connects the run page's parts: fetches updates, redraws, and responds to the viewer.

// =============================================================================
// Imports
// =============================================================================

import { MAX_ANTS, drawAnthill, placeAnts }   from "./antlayer.js";
import { drawBackdrops }                      from "./backdrop.js";
import { element, flash, linkTo, marchingAnt, setClass, setText, pageParts, say } from "./dom.js";
import { dateText }                           from "./format.js";
import { matcher, regexToggle }               from "./search.js";
import { chooseMap, renderMap }               from "./lanemap.js";
import { renderLatest }                       from "./latest.js";
import { STATUSES, antPlaces, countStatuses } from "./logic.js";
import { countHits, describeLog, emptyText, readLog, renderLog } from "./logpane.js";
import { notePlaces, onResize, onScrollUp, scrollBehavior, scrollToEnd, slideFrom } from "./motion.js";
import { drawNavbar }                         from "./navbar.js";
import { chosenOrganization, inOrganization, readOrganizations } from "./orgs.js";
import { applyFolding, rememberTasksFolded, tasksFoldedLast, toggleArea } from "./folding.js";
import { resultNodesFor }                     from "./result.js";
import { popup }                              from "./popup.js";
import { fetchJson, readSession, send }       from "./session.js";
import { statusShape }                        from "./shapes.js";
import { allOpen, applyLog, applyUpdate, resetLog, resetRun, runPath, shownTaskIds,
         skippedTaskCount, state } from "./state.js";
import { replayFrame, replaySpeed }           from "./replay.js";
import { showLaunch, wireLaunchButtons }      from "./launched.js";
import { runPageSplits, startPanels }         from "./panels.js";
import { renderSummary }                      from "./summary.js";


// =============================================================================
// Constants
// =============================================================================

const START_WAIT_MS   = 20000;
const POLL_IDLE_MS    = 5000;
const SEARCH_DELAY_MS = 250;
const GLIDE_MS        = 900;
const READING_LINE    = 0.3;
const SUMMARY_WIDTH   = 312;
const TABS            = ["log", "latest"];
const REPLAY_STEP_MS  = 100;
const FILTER_STATUSES = STATUSES.filter((status) => status !== "interrupted");

const page = pageParts(["run-links", "brand", "strip-headline", "run-picker", "run-state", "run-version", "headline", "reason", "main-button", "now",
   "attention", "attention-section", "attention-title", "totals", "ring-block", "search", "host-filter", "follow",
   "skipped", "toggle-all", "status-filter", "track", "log-bar", "all-hosts", "log-note", "hits",
   "full-page", "download", "log", "log-empty", "result", "latest", "new-below", "layout", "lanes",
   "time-content", "message", "replay", "run-again", "run-edit", "cancel-run", "launch-problem", "asked-section",
   "asked"]);

const unseen        = new Set();
let runListKey      = "";
// The full-page log is this page with only the log showing, so it has every log control.
const fullPage      = new URLSearchParams(location.search).has("full");
let follow          = true;
let followByDefault = true;
let liveRefresh     = 800;

// While a jump is gliding to its target, redrawing must not put the old place back.
let glidingUntil = 0;

// The finished run being replayed, and when the replay began; ``null`` when not replaying.
let replay = null;
// Whether the run shown is an inventory's read, which has a log and nothing else.
let readRun = false;

// The run page's parts for a run Antsible started.
const launchParts = { section: page["asked-section"], body: page.asked, cancel: page["cancel-run"],
                      artifacts: { section: document.getElementById("artifacts-section"),
                                   body: document.getElementById("artifacts") },
                      again: page["run-again"], edit: page["run-edit"],
                      workflow: { section: document.getElementById("workflow-section"),
                                  title: document.getElementById("workflow-title"),
                                  follow: document.getElementById("follow-workflow"),
                                  note: document.getElementById("workflow-note"),
                                  graph: document.getElementById("workflow-graph") } };

// The organization whose runs are listed.
let organization = "";


// =============================================================================
// Helpers
// =============================================================================

function showMessage(text) {
  say(page.message, text);
}

function report(action) {
  return (...values) => Promise.resolve(action(...values)).catch((error) => showMessage(error.message));
}

function setFollow(value) {
  follow = value;
  page.follow.setAttribute("aria-pressed", String(value));
}

function isFollowing() {
  return follow;
}

// Following means being at the end, always, whatever changed and whenever it did.
function holdEnd() {
  if (follow && !scroller().hidden) scrollToEnd(scroller());
}

function scroller() {
  return page[state.tab];
}


// =============================================================================
// Keeping the reader's place
// =============================================================================

// The line at the top of the view, and where it sits, so it can be put back there after
// lines are inserted above it.
function readingPosition(container) {
  const top  = container.getBoundingClientRect().top;
  const line = [...container.querySelectorAll(".log-line, .lane-row, .latest-line")]
    .find((node) => node.getBoundingClientRect().bottom > top);
  return line ? { line, offset: line.getBoundingClientRect().top } : null;
}

function restorePosition(container, position) {
  if (!position?.line.isConnected) return;
  const moved = position.line.getBoundingClientRect().top - position.offset;
  if (Math.abs(moved) >= 1) container.scrollTop += moved;
}

// Redraw one scrolling area without sudden jumps.
function redraw(container, draw, atEnd) {
  const places   = notePlaces(container);
  const position = atEnd || Date.now() < glidingUntil ? null : readingPosition(container);
  draw();
  if (atEnd) scrollToEnd(container);
  else       restorePosition(container, position);
  slideFrom(container, places);
}

function groupNode(taskId) {
  return page.log.querySelector(`[data-fold="${CSS.escape(taskId)}"]`);
}

function updateNewBelow() {
  const bottom = page.log.getBoundingClientRect().bottom;
  for (const id of unseen) {
    const node = groupNode(id);
    if (!node || node.getBoundingClientRect().top < bottom) unseen.delete(id);
  }
  page["new-below"].hidden = !unseen.size || isFollowing() || state.tab !== "log";
  setText(page["new-below"], `${unseen.size} new task${unseen.size === 1 ? "" : "s"} below ↓`);
}

function bringIntoView(node, behavior = scrollBehavior()) {
  if (!node) return;
  const view   = page.log.getBoundingClientRect();
  const target = page.log.scrollTop + node.getBoundingClientRect().top - view.top - view.height * READING_LINE;
  glidingUntil = Date.now() + GLIDE_MS;
  page.log.scrollTo({ top: target, behavior });
}


// =============================================================================
// Rendering
// =============================================================================

function renderFilters() {
  const counts = countStatuses([...state.cells.values()], state.run.outcome);
  for (const chip of page["status-filter"].children) {
    const { status } = chip.dataset;
    const count = counts[status];
    chip.setAttribute("aria-pressed", String(state.filters.statuses.has(status)));
    setText(chip.lastElementChild, String(count));
    chip.hidden = count === 0 && !state.filters.statuses.has(status);
  }
  const skipped = skippedTaskCount();
  setText(page.skipped, skipped ? `Skipped ${skipped}` : "Skipped");
  page.skipped.title = "Show skipped results and tasks that every host skipped";
  page.skipped.setAttribute("aria-pressed", String(state.filters.showSkipped));
  setText(page["toggle-all"], allOpen() ? "Collapse all" : "Expand all");
}

function renderTabs() {
  for (const button of document.querySelectorAll("[data-tab]")) {
    button.setAttribute("aria-pressed", String(button.dataset.tab === state.tab));
  }
  for (const button of document.querySelectorAll("[data-order]")) {
    button.setAttribute("aria-pressed", String(button.dataset.order === state.log.order));
  }
  for (const tab of TABS) page[tab].hidden = tab !== state.tab;
  page.result.hidden         = !state.result;
  document.body.dataset.result = String(state.result);
  page["all-hosts"].hidden = !state.soloHost && !state.filters.host;
}

// Ants are placed while drawing, before any slide starts, so they aim at where bars end up.
function renderLogPane() {
  const log = readLog();
  redraw(page.log, () => {
    const running = state.run.outcome === "running";
    renderLog(page.log, log);
    placeAnts(page.log, running ? antPlaces([...state.cells.values()], hostOrder(), MAX_ANTS) : []);
    drawAnthill(page.log, running || !state.run.outcome ? 0 : Math.min(hostOrder().length, MAX_ANTS));
  }, isFollowing());
  describeLog(page["log-note"], log);
  setText(page["log-empty"], emptyText(log));
  page["log-empty"].hidden = !page["log-empty"].textContent;
  page.hits.hidden         = !state.filters.text;
  if (state.filters.text) setText(page.hits, `${countHits(log)} matching`);
}

function hostOrder() {
  return [...new Set([...state.plays.values()].flatMap((play) => play.hosts))];
}

// Where the task map goes, as the person chose it (Auto, Top or Right), kept in this browser.
const PLACE_STORAGE = "antsible-map-place";
let mapChoice = "auto";
try {
  mapChoice = localStorage.getItem(PLACE_STORAGE) ?? "auto";
} catch {
  // Not kept: Auto it is.
}

function wireMapPlace() {
  const buttons = [...document.querySelectorAll("#map-place [data-place]")];
  const mark = () => { for (const button of buttons) button.setAttribute("aria-pressed", String(button.dataset.place === mapChoice)); };
  for (const button of buttons) {
    button.addEventListener("click", () => {
      mapChoice = button.dataset.place;
      try {
        localStorage.setItem(PLACE_STORAGE, mapChoice);
      } catch {
        // It applies to this page all the same.
      }
      mark();
      renderMapPane();
    });
  }
  mark();
}

function renderMapPane() {
  if (fullPage) return;
  const { place, kind, width } = chooseMap(page.layout.clientWidth - SUMMARY_WIDTH, mapChoice);
  document.body.dataset.place = place;
  document.body.dataset.map = kind;
  // At the side, the map widens to hold a box per host (unless its width was dragged).
  if (width) page.layout.style.setProperty("--map-fit", `${width}px`);
  else page.layout.style.removeProperty("--map-fit");
  // Following keeps the map at its newest task too, as it keeps the log at its end.
  redraw(page.lanes, () => renderMap(page.lanes, kind), isFollowing());
}

function render() {
  const walking = state.run.outcome === "running" ? "brand walking" : "brand";
  setClass(page.brand, walking);
  page.replay.hidden = !state.runId || readRun || (state.run.outcome === "running" && !replay);
  setText(page.replay, replay ? "Stop replay" : "Replay");
  renderTabs();
  renderFilters();
  renderSummary(page);
  renderMapPane();
  if (state.tab === "latest") redraw(page.latest, () => renderLatest(page.latest), isFollowing());
  if (state.tab === "log")    renderLogPane();
  updateNewBelow();
  holdEnd();
}

async function renderResult() {
  const cellId = state.selected;
  const detail = await fetchJson(runPath(`cells/${encodeURIComponent(cellId)}`));
  if (state.selected !== cellId) return;

  const folds  = new Map([...page.result.querySelectorAll("details > summary")]
    .map((node) => [node.textContent, node.parentElement.open]));
  const same   = page.result.dataset.cell === cellId;
  const scroll = page.result.scrollTop;
  const body   = element("div", "result");
  body.append(...resultNodesFor(detail));
  page.result.replaceChildren(body);
  page.result.dataset.cell = cellId;
  if (!same) {
    page.result.scrollTop = 0;
    return;
  }
  for (const node of page.result.querySelectorAll("details > summary")) {
    if (folds.has(node.textContent)) node.parentElement.open = folds.get(node.textContent);
  }
  page.result.scrollTop = scroll;
}


// =============================================================================
// Data
// =============================================================================

function updateLinks() {
  const address = new URLSearchParams(location.search);
  if (fullPage) address.delete("full");
  else address.set("full", "1");
  const query = address.toString();
  page["full-page"].href = `run.html${query ? `?${query}` : ""}#${encodeURIComponent(state.runId)}`;
  setText(page["full-page"], fullPage ? "Back to the run" : "Full page");
  page.download.href     = runPath(`log?order=${state.log.order}`);
  page.download.download = `${state.runId}${state.log.order === "arrival" ? "-as-it-happened" : ""}.log`;
}

function openRun(runId) {
  resetRun(runId);
  unseen.clear();
  page.log.replaceChildren();
  page.lanes.replaceChildren();
  page.search.value  = "";
  page.log.scrollTop = 0;
  setFollow(followByDefault);
  location.hash      = runId;
  updateLinks();
}

async function refreshLog() {
  const { runId, log } = state;
  const update = await fetchJson(runPath(`lines?order=${log.order}&since=${log.version}`));
  if (runId === state.runId && log === state.log) applyLog(update);
}

async function refreshRun() {
  const runId  = state.runId;
  const before = state.version;
  const update = await fetchJson(runPath(`state?since=${before}`));
  if (runId !== state.runId) return;

  if (before !== 0) for (const task of update.tasks) unseen.add(task.id);
  applyUpdate(update);
  if (state.log.version !== state.version) await refreshLog();
  if (update.version !== before && state.filters.text) await runSearch();
  render();
  if (before === 0 && state.run.outcome !== "running") showProblem();
  if (state.result && update.cells.some((cell) => cell.id === state.selected)) await renderResult();
}

// A run just launched has no folder until Ansible starts: until then, a pop-up over the page with
// a marching ant and what it is doing (waiting its turn, reading its inventory first, or getting
// ready), from its launch record, and a Cancel button. It closes by itself once the run shows.
// True while there is such a launch to wait for (or to say why it never started).
const WAITING_WORDS = { inventory: "Reading the inventory first", starting: "Loading", "": "Waiting for its turn" };
let waitKey = "";
let waitBox = null;
let waitDismissed = false;
const wait = {
  holder: element("div", "launch-wait"),
  title : element("h2", "launch-wait-title"),
  ant   : marchingAnt("Loading"),
  words : element("p", "launch-wait-words"),
  cancel: element("button", "button", "Cancel the run"),
};
wait.words.setAttribute("role", "status");
wait.cancel.type = "button";
wait.holder.append(wait.title, wait.ant, wait.words, wait.cancel);

function closeWait() {
  if (waitBox?.isOpen()) waitBox.close();
}

async function launchWait(runId) {
  const launch = await fetchJson(inOrganization(`api/launch-of?run=${encodeURIComponent(runId)}`, organization)).catch(() => null);
  if (!launch) return false;
  const pending = ["queued", "running"].includes(launch.state);
  const words = pending ? WAITING_WORDS[launch.phase] ?? "Loading"
    : launch.state === "cancelled" ? "Cancelled before it started."
    : launch.message || `It ended without starting (${launch.state}).`;
  const key = `${pending}|${words}|${launch.can_cancel}`;
  if (key !== waitKey) {
    waitKey = key;
    setText(wait.title, launch.template);
    wait.ant.hidden = !pending;
    wait.ant.setAttribute("aria-label", words);
    setText(wait.words, words);
    wait.words.classList.toggle("failed", !pending);
    wait.cancel.hidden = !pending || !launch.can_cancel;
  }
  wait.cancel.onclick = async () => {
    wait.cancel.disabled = true;
    const result = await send("api/runs/cancel", { org: organization, run: runId });
    wait.cancel.disabled = false;
    setText(wait.words, result.ok ? "Cancelling…" : result.body.error ?? "It could not be cancelled.");
  };
  waitBox ??= popup(wait.holder, { label: "Starting the run", closed: () => { waitDismissed = true; } });
  if (!waitDismissed) waitBox.open();
  state.waitingFor = launch.template;
  setText(page.headline, launch.template);
  return true;
}

async function refreshRunList() {
  const runs = await fetchJson(inOrganization("api/runs", organization));
  const key  = JSON.stringify(runs);
  if (key !== runListKey) {
    runListKey = key;
    page["run-picker"].replaceChildren(...runs.map((run) => {
      const when   = dateText(run.started);
      const option = element("option", "", `${run.playbook} · ${when} · ${run.outcome}`);
      option.value = run.id;
      return option;
    }));
  }

  // Also covers a run whose folder was deleted while it was being viewed.
  // A run just launched has no folder until Ansible starts, so wait a little for it before
  // showing the newest run instead.
  const wanted  = decodeURIComponent(location.hash.slice(1));
  const waiting = Boolean(wanted) && !state.runId && !runs.some((run) => run.id === wanted) && await launchWait(wanted);
  if (!waiting) {
    closeWait();
    state.waitingFor = null;
  }
  if (runs.length && !waiting && !runs.some((run) => run.id === state.runId)) {
    const listed = runs.some((run) => run.id === wanted);
    if (listed || !wanted || state.runId || performance.now() > START_WAIT_MS) {
      openRun(listed ? wanted : runs[0].id);
    }
  }
  if (state.runId) page["run-picker"].value = state.runId;
  const shownRun = runs.find((run) => run.id === state.runId);
  // An inventory's read has no tasks: nothing to replay, and no task map to draw.
  readRun = Boolean(shownRun?.read_inventory);
  document.getElementById("map").hidden = readRun;
  drawRunLinks(shownRun);
}

// Where a run came from, each a link: every run, its project, its template, who launched it.
function drawRunLinks(run) {
  const inOrg = (address) => `${address}${inOrganization("", organization)}`;
  const parts = [linkTo("‹ All runs", inOrg("runs.html"), "Back to the Runs page")];
  if (run?.project) {
    parts.push(linkTo(run.project_name ?? run.project, `${inOrg("projects.html")}#${encodeURIComponent(run.project)}`, "Open its project"));
  }
  if (run?.read_inventory) {
    parts.push(linkTo(run.inventory_name ?? run.read_inventory, `${inOrg("inventory.html")}#${encodeURIComponent(`i:${run.read_inventory}`)}`,
                      "Open the inventory that was read"));
  }
  if (run?.template && run.template_slug) {
    parts.push(linkTo(run.template, `${inOrg("launch.html")}#${encodeURIComponent(run.project)}/${encodeURIComponent(run.template_slug)}`,
                      "Open its template on Launch"));
  }
  if (run?.launched_by) parts.push(`by ${run.launched_by}`);
  if (run) document.title = `${run.playbook} · Run · Antsible`;
  page["run-links"].replaceChildren(...parts.flatMap((part, index) => (index ? [" · ", part] : [part])));
}

async function runSearch() {
  const text          = page.search.value.trim();
  const regex         = searchMode?.regex() ?? false;
  searchMode?.test();
  state.filters.text    = text.toLowerCase();
  state.filters.test    = text ? matcher(text, { regex }) : null;
  state.filters.matches = text
    ? new Set(await fetchJson(runPath(`search?q=${encodeURIComponent(text)}${regex ? "&regex=1" : ""}`))) : null;
}

// The output search's .* toggle (search.js).
let searchMode = null;

async function poll() {
  try {
    await refreshRunList();
    // A replay draws its own frames, and the run it shows has finished, so nothing is fetched.
    if (state.runId && !replay) await refreshRun();
    if (state.runId) await showLaunch(launchParts, organization, state.runId, state.run.outcome);
    else if (!state.runId)      render();
    showMessage(null);
  } catch (error) {
    showMessage(`Cannot reach Antsible: ${error.message}. Trying again.`);
  }
  setTimeout(poll, state.run.outcome === "running" ? liveRefresh : POLL_IDLE_MS);
}


// =============================================================================
// Actions
// =============================================================================

function showPane(pane) {
  document.body.dataset.pane = pane;
  for (const button of document.querySelectorAll("[data-pane-button]")) {
    button.setAttribute("aria-pressed", String(button.dataset.paneButton === pane));
  }
}

function showTab(tab) {
  state.tab = tab;
  showPane("log");
  render();
}

// A finished run opens at what went wrong, rather than at its first line.
function showProblem() {
  const cell = state.cells.get(page["main-button"].hidden ? null : page["main-button"].dataset.goto);
  if (!cell || state.tab !== "log") return;
  setFollow(false);
  state.selected = cell.id;
  render();
  bringIntoView(lineNode(cell.id), "auto");
}

function lineNode(cellId) {
  return page.log.querySelector(`[data-line="${CSS.escape(cellId)}"]`);
}

function isInView(node) {
  const view = page.log.getBoundingClientRect();
  const line = node.getBoundingClientRect();
  return line.top >= view.top && line.bottom <= view.bottom;
}

function closeResult() {
  state.result = false;
  render();
}

// Show a result's lines in the log and, when asked, its details beside them. Following carries on
// when the line was already in view, since nothing had to move to show it.
async function showCell(cellId, withResult) {
  const cell = state.cells.get(cellId);
  if (!cell) return;
  const shown = state.tab === "log" ? lineNode(cellId) : null;
  const stay  = isFollowing() && shown !== null && isInView(shown);
  state.selected = cellId;
  state.shut.delete(cell.task);
  if (state.soloHost && state.soloHost !== cell.host) state.soloHost = null;
  state.result = withResult;
  if (!stay) setFollow(false);
  showTab("log");
  const line = lineNode(cellId);
  if (stay)                  holdEnd();
  else if (!line)            bringIntoView(groupNode(cell.task));
  else if (!isInView(line))  bringIntoView(line);
  if (line) flash(line);
  if (withResult) await renderResult();
  if (stay) holdEnd();
}

function showTask(taskId) {
  state.shut.delete(taskId);
  setFollow(false);
  showTab("log");
  bringIntoView(groupNode(taskId));
}

function foldTask(taskId) {
  setFollow(false);
  if (!state.shut.delete(taskId)) state.shut.add(taskId);
  render();
}

function foldAll() {
  const folding = allOpen();
  if (folding) for (const id of shownTaskIds()) state.shut.add(id);
  else         state.shut.clear();
  state.prefersFolded = folding;
  rememberTasksFolded(folding);
  render();
}

function showHost(host) {
  state.soloHost = state.soloHost === host ? null : host;
  render();
}

// Clears every way of narrowing the hosts: one host picked, and the Hosts box.
function showAllHosts() {
  state.soloHost            = null;
  state.filters.host        = "";
  page["host-filter"].value = "";
  render();
}

async function showOrder(order) {
  resetLog(order);
  updateLinks();
  await refreshLog();
  render();
}

// Replay a finished run from its recording: the page is sent frames shaped like live updates,
// so everything moves as it did during the run, only faster.
async function startReplay() {
  const runId   = state.runId;
  const full    = await fetchJson(runPath("state?since=0"));
  const fullLog = await fetchJson(runPath(`lines?order=${state.log.order}&since=0`));
  if (runId !== state.runId || full.run.outcome === "running") return;

  const order = state.log.order;
  resetRun(runId);
  resetLog(order);
  unseen.clear();
  page.log.replaceChildren();
  page.lanes.replaceChildren();
  setFollow(true);
  replay            = { runId, full, fullLog, began: performance.now(), frame: 0 };
  state.replaySpeed = replaySpeed(full.run);
  stepReplay();
}

function stepReplay() {
  if (!replay || replay.runId !== state.runId) {
    replay = null;
    return;
  }
  const { full, fullLog } = replay;
  const at       = full.run.started + (performance.now() - replay.began) / 1000 * state.replaySpeed;
  const finished = at >= full.run.ended;
  replay.frame  += 1;
  const frame    = finished ? { update: full, log: fullLog } : replayFrame(full, fullLog, at, replay.frame);
  applyUpdate(frame.update);
  applyLog(frame.log);
  if (finished) {
    replay            = null;
    state.replaySpeed = 0;
  }
  render();
  if (replay) replay.timer = setTimeout(stepReplay, REPLAY_STEP_MS);
}

function stopReplay() {
  replay.began = -Infinity;
  clearTimeout(replay.timer);
  stepReplay();
}

const ACTIONS = {
  box       : (id) => showCell(id, state.result),
  line      : (id) => showCell(id, true),
  goto      : (id) => showCell(id, state.result),
  close     : closeResult,
  foldArea  : (name) => { toggleArea(name); render(); },
  jump      : showTask,
  fold      : foldTask,
  host      : showHost,
  tab       : showTab,
  order     : showOrder,
  paneButton: showPane,
};

function handleClick(event) {
  const selector = Object.keys(ACTIONS)
    .map((name) => `[data-${name.replace(/[A-Z]/g, (letter) => `-${letter.toLowerCase()}`)}]`).join();
  const target   = event.target.closest(selector);
  if (!target || target.disabled) return undefined;
  const name = Object.keys(ACTIONS).find((key) => target.dataset[key] !== undefined);
  return ACTIONS[name](target.dataset[name]);
}


// =============================================================================
// Controls
// =============================================================================

function connectFilters() {
  for (const status of FILTER_STATUSES) {
    const chip = element("button", "chip");
    chip.dataset.status = status;
    chip.append(statusShape(status), `${status} `, element("b"));
    chip.addEventListener("click", () => {
      if (!state.filters.statuses.delete(status)) state.filters.statuses.add(status);
      render();
    });
    page["status-filter"].append(chip);
  }
  page["host-filter"].addEventListener("input", () => {
    state.filters.host = page["host-filter"].value.trim().toLowerCase();
    hostMode.test();
    render();
  });
  const hostMode = regexToggle(page["host-filter"], () => {
    state.filters.hostRegex = hostMode.regex();
    hostMode.test();
    render();
  });
  page.skipped.addEventListener("click", () => {
    state.filters.showSkipped = !state.filters.showSkipped;
    render();
  });

  let pending;
  page.search.addEventListener("input", () => {
    clearTimeout(pending);
    pending = setTimeout(report(async () => { await runSearch(); render(); }), SEARCH_DELAY_MS);
  });
  searchMode = regexToggle(page.search, report(async () => { await runSearch(); render(); }));
}

function connectControls() {
  connectFilters();
  document.body.addEventListener("click", report(handleClick));
  page["toggle-all"].addEventListener("click", foldAll);
  page["all-hosts"].addEventListener("click", showAllHosts);
  page.replay.addEventListener("click", report(() => (replay ? stopReplay() : startReplay())));
  page.follow.addEventListener("click", () => { setFollow(!follow); render(); });
  page["new-below"].addEventListener("click", () => { const [id] = unseen; bringIntoView(groupNode(id)); });
  document.addEventListener("keydown", (event) => { if (event.key === "Escape" && state.result) closeResult(); });
  for (const tab of TABS) {
    onScrollUp(page[tab], () => setFollow(false));
    onResize(page[tab], holdEnd);
  }
  // Scrolling the task map back to read it stops following too, so it is not pulled away.
  if (page.lanes) onScrollUp(page.lanes, () => setFollow(false));
  page.log.addEventListener("scroll", updateNewBelow);
  page["run-picker"].addEventListener("change", report(async () => {
    openRun(page["run-picker"].value);
    await refreshRun();
  }));
  new ResizeObserver(() => render()).observe(page.layout);
}


// =============================================================================
// Entry Point
// =============================================================================

async function start() {
  if (fullPage) document.body.dataset.full = "";
  drawNavbar("runs");
  drawBackdrops();
  applyFolding();
  state.prefersFolded = tasksFoldedLast();
  const { display } = await readSession();
  organization      = chosenOrganization((await readOrganizations()).organizations);
  liveRefresh               = display.refresh_ms;
  state.tab                 = display.view;
  state.filters.showSkipped = display.show_skipped;
  followByDefault           = display.follow;
  setFollow(followByDefault);
  connectControls();
  if (!fullPage) startPanels("run", runPageSplits(page.layout));
  wireMapPlace();
  wireLaunchButtons(launchParts, (message) => {
    say(page["launch-problem"], message);
  });
  poll();
}

start().catch((error) => showMessage(error.message));
