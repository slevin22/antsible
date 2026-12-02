// =============================================================================
// Constants
// =============================================================================

const STATUSES        = ["running", "ok", "changed", "failed", "unreachable", "skipped", "ignored"];
const GRID_MARKS      = { running: "…", ok: "✓", changed: "~", failed: "✗",
                          unreachable: "!", skipped: "–", ignored: "i" };
const ALWAYS_OPEN     = new Set(["running", "failed", "unreachable"]);
const LARGE_TASK      = 25;
const POLL_LIVE_MS    = 800;
const POLL_IDLE_MS    = 5000;
const SEARCH_DELAY_MS = 250;
const FOLLOW_MARGIN   = 80;
const OUTPUT_FIELDS   = ["msg", "stdout", "stderr", "exception"];
const DUPLICATES      = new Set(["stdout_lines", "stderr_lines", "invocation", "diff", "results"]);


// =============================================================================
// State
// =============================================================================

const page = Object.fromEntries(
  ["run-picker", "run-state", "run-time", "log-link", "status-filter", "host-filter",
   "search", "follow", "main", "detail", "message"]
    .map((id) => [id, document.getElementById(id)]));

const state = {
  runId: null, view: "tasks", run: {}, version: 0, clockOffset: 0,
  plays: new Map(), tasks: new Map(), cells: new Map(), cellsByTask: new Map(),
  statuses: new Set(), matches: null, toggled: new Map(), selected: null, runListKey: "",
};


// =============================================================================
// Helpers
// =============================================================================

// Task output is untrusted, so text only ever reaches the page through textContent.
function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

async function fetchJson(path) {
  const response = await fetch(path);
  if (!response.ok) throw new Error(`${response.status} for ${path}`);
  return response.json();
}

function runPath(suffix) {
  return `api/runs/${encodeURIComponent(state.runId)}/${suffix}`;
}

function formatSeconds(seconds) {
  if (seconds < 60)   return `${seconds.toFixed(1)}s`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ${Math.floor(seconds % 60)}s`;
  return `${Math.floor(seconds / 3600)}h ${Math.floor((seconds % 3600) / 60)}m`;
}

function serverNow() {
  return Date.now() / 1000 + state.clockOffset;
}

function elapsed(item, stillRunning) {
  if (!item.started) return "";
  if (item.ended)    return formatSeconds(item.ended - item.started);
  return stillRunning ? formatSeconds(Math.max(0, serverNow() - item.started)) : "";
}

function cellsOf(taskId) {
  return [...(state.cellsByTask.get(taskId) ?? new Map()).values()];
}

function shownStatus(cell) {
  return cell.status === "running" && state.run.outcome !== "running" ? "interrupted" : cell.status;
}

function isVisible(cell) {
  const host = page["host-filter"].value.trim().toLowerCase();
  return (!host || cell.host.toLowerCase().includes(host))
      && (!state.statuses.size || state.statuses.has(cell.status))
      && (!state.matches || state.matches.has(cell.id));
}

function isFiltering() {
  return Boolean(page["host-filter"].value.trim() || state.statuses.size || state.matches);
}

function inInventoryOrder(play, cells) {
  const position = new Map(play.hosts.map((host, index) => [host, index]));
  return cells.sort((a, b) => (position.get(a.host) ?? 1e9) - (position.get(b.host) ?? 1e9));
}

function showMessage(text) {
  page.message.hidden      = !text;
  page.message.textContent = text ?? "";
}


// =============================================================================
// Task list
// =============================================================================

function isOpen(task, cells) {
  if (state.toggled.has(task.id)) return state.toggled.get(task.id);
  if (isFiltering())              return true;
  return cells.length <= LARGE_TASK || cells.some((cell) => ALWAYS_OPEN.has(cell.status));
}

function countsNode(cells) {
  const node = element("span", "counts");
  for (const status of STATUSES) {
    const count = cells.filter((cell) => cell.status === status).length;
    if (count) node.append(element("span", status, `${count} ${status}`));
  }
  return node;
}

function rowNode(cell) {
  const status = shownStatus(cell);
  const row    = element("button", `row${cell.id === state.selected ? " selected" : ""}`);
  const notes  = [cell.items   ? `${cell.items} items`     : "",
                  cell.retries ? `${cell.retries} retries` : "",
                  cell.summary].filter(Boolean);
  row.dataset.cell = cell.id;
  row.append(
    element("span", status,    status),
    element("span", "host",    cell.host),
    element("span", "time",    elapsed(cell, status === "running")),
    element("span", "summary", notes.join(" · ")));
  return row;
}

function taskNode(play, task) {
  const all     = cellsOf(task.id);
  const visible = inInventoryOrder(play, all.filter(isVisible));
  if (isFiltering() && !visible.length) return null;

  const open = isOpen(task, all);
  const node = element("section", "task");
  const head = element("button", "task-head");
  head.dataset.task = task.id;
  head.setAttribute("aria-expanded", String(open));
  head.append(
    element("span", "",          open ? "▾" : "▸"),
    element("span", "task-name", `${task.handler ? "Handler: " : ""}${task.name}`),
    element("span", "task-meta", `${all.length}/${play.hosts.length} hosts`),
    countsNode(all));

  node.append(head);
  if (open) node.append(...visible.map(rowNode));
  return node;
}

function taskListNodes() {
  return [...state.plays.values()].flatMap((play) => [
    element("h2", "", `Play: ${play.name}`),
    ...play.order.map((id) => state.tasks.get(id)).filter(Boolean)
      .map((task) => taskNode(play, task)).filter(Boolean),
    ...play.notices.map((text) => element("p", "notice", text)),
  ]);
}


// =============================================================================
// Grid
// =============================================================================

function gridCell(cell, task) {
  const box = element("td");
  if (!cell || !isVisible(cell)) return box;

  const status = shownStatus(cell);
  const button = element("button", `${status}${cell.id === state.selected ? " selected" : ""}`,
                         GRID_MARKS[status] ?? "?");
  button.dataset.cell = cell.id;
  button.title        = `${cell.host}: ${task.name}: ${status}`;
  button.setAttribute("aria-label", button.title);
  box.append(button);
  return box;
}

function gridNode(play) {
  const tasks = play.order.map((id) => state.tasks.get(id)).filter(Boolean);
  const head  = element("tr");
  head.append(element("th", "", "Host"));
  for (const task of tasks) {
    const column = element("th");
    const label  = element("div", "column", task.name);
    label.title  = task.name;
    column.append(label);
    head.append(column);
  }

  const body   = element("tbody");
  const filter = page["host-filter"].value.trim().toLowerCase();
  for (const host of play.hosts.filter((name) => name.toLowerCase().includes(filter))) {
    const row = element("tr");
    row.append(element("th", "", host));
    for (const task of tasks) row.append(gridCell(state.cellsByTask.get(task.id)?.get(host), task));
    body.append(row);
  }

  const table = element("table", "grid");
  const top   = element("thead");
  const wrap  = element("div", "grid-wrap");
  top.append(head);
  table.append(top, body);
  wrap.append(table);
  wrap.dataset.scroll = play.id;
  return wrap;
}

function gridNodes() {
  return [...state.plays.values()].flatMap((play) =>
    [element("h2", "", `Play: ${play.name}`), gridNode(play)]);
}


// =============================================================================
// Details
// =============================================================================

function block(title, text) {
  const nodes = document.createDocumentFragment();
  nodes.append(element("h4", "", title), element("pre", "", text));
  return nodes;
}

function folded(title, text) {
  const node = element("details");
  node.append(element("summary", "", title), element("pre", "", text));
  return node;
}

function asText(value) {
  return typeof value === "string" ? value : JSON.stringify(value, null, 2);
}

function diffText(diff) {
  return (Array.isArray(diff) ? diff : [diff]).map((part) =>
    part?.prepared ?? `--- before\n${part?.before ?? ""}\n+++ after\n${part?.after ?? ""}`).join("\n");
}

function resultNodes(result) {
  const nodes = document.createDocumentFragment();
  for (const name of OUTPUT_FIELDS) {
    if (result[name]) nodes.append(block(name, asText(result[name])));
  }
  if (result.diff && Object.keys(result.diff).length) nodes.append(block("diff", diffText(result.diff)));

  const rest = Object.fromEntries(Object.entries(result).filter(([name]) =>
    !OUTPUT_FIELDS.includes(name) && !DUPLICATES.has(name) && !name.startsWith("_ansible_")));
  if (Object.keys(rest).length) nodes.append(block("result", asText(rest)));
  if (result.invocation)        nodes.append(folded("Module arguments", asText(result.invocation)));
  return nodes;
}

function loopNode(item) {
  const node = element("details");
  node.append(element("summary", item.status, `${item.status}: ${asText(item.label ?? "")}`),
              resultNodes(item.result));
  return node;
}

function detailNodes(detail) {
  const task  = state.tasks.get(detail.task);
  const head  = element("div", "detail-head");
  const close = element("button", "", "Close");
  close.dataset.close = "true";
  head.append(element("h3", "", task?.name ?? ""), close);

  const nodes = [
    head,
    element("p", shownStatus(detail),
            `${detail.host}${detail.delegated ? ` → ${detail.delegated}` : ""}: ${shownStatus(detail)}`),
    element("p", "task-meta", `${task?.action ?? ""}  ${task?.path ?? ""}`),
  ];
  if (detail.included.length) nodes.push(block("included", detail.included.join("\n")));
  if (detail.loop.length) {
    nodes.push(element("h4", "", "Loop items"), ...detail.loop.map(loopNode));
  }
  nodes.push(resultNodes(detail.result));
  if (detail.debug.length) {
    nodes.push(folded(`Debug output (${detail.debug.length} lines)`, detail.debug.join("\n")));
  }
  return nodes;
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
// Rendering
// =============================================================================

function renderHeader() {
  const outcome = state.run.outcome ?? "";
  page["run-state"].textContent = outcome;
  page["run-state"].className   = `badge ${outcome}`;
  page["run-time"].textContent  = elapsed(state.run, outcome === "running");
  for (const tab of document.querySelectorAll("[data-view]")) {
    tab.setAttribute("aria-selected", String(tab.dataset.view === state.view));
  }
  for (const chip of page["status-filter"].children) {
    chip.setAttribute("aria-pressed", String(state.statuses.has(chip.dataset.status)));
  }
}

function rememberFocus() {
  const { cell, task } = document.activeElement?.dataset ?? {};
  if (cell) return `[data-cell="${CSS.escape(cell)}"]`;
  return task ? `[data-task="${CSS.escape(task)}"]` : null;
}

function render() {
  const main    = page.main;
  const focused = rememberFocus();
  const atEnd   = main.scrollHeight - main.scrollTop - main.clientHeight < FOLLOW_MARGIN;
  const top     = main.scrollTop;
  const scrolls = new Map([...main.querySelectorAll("[data-scroll]")]
    .map((node) => [node.dataset.scroll, [node.scrollLeft, node.scrollTop]]));

  renderHeader();
  const nodes = state.view === "grid" ? gridNodes() : taskListNodes();
  main.replaceChildren(...(nodes.length ? nodes : [element("p", "notice", "Nothing to show yet.")]));

  for (const node of main.querySelectorAll("[data-scroll]")) {
    [node.scrollLeft, node.scrollTop] = scrolls.get(node.dataset.scroll) ?? [0, 0];
  }
  const follow   = page.follow.checked && atEnd && state.run.outcome === "running";
  main.scrollTop = follow ? main.scrollHeight : top;
  if (focused) main.querySelector(focused)?.focus({ preventScroll: true });
}


// =============================================================================
// Data
// =============================================================================

function resetRun(runId) {
  Object.assign(state, { runId, run: {}, version: 0, matches: null });
  for (const map of [state.plays, state.tasks, state.cells, state.cellsByTask, state.toggled]) map.clear();
  page.search.value       = "";
  page["log-link"].href   = runPath("log");
  page["log-link"].download = `${runId}.log`;
  location.hash           = runId;
  closeDetail();
}

function store(update) {
  state.run         = update.run;
  state.version     = update.version;
  state.clockOffset = update.now - Date.now() / 1000;
  for (const play of update.plays) state.plays.set(play.id, play);
  for (const task of update.tasks) state.tasks.set(task.id, task);
  for (const cell of update.cells) {
    state.cells.set(cell.id, cell);
    if (!state.cellsByTask.has(cell.task)) state.cellsByTask.set(cell.task, new Map());
    state.cellsByTask.get(cell.task).set(cell.host, cell);
  }
}

async function refreshRun() {
  const runId  = state.runId;
  const before = state.version;
  const update = await fetchJson(runPath(`state?since=${before}`));
  if (runId !== state.runId) return;

  store(update);
  const changed = update.version !== before;
  if (changed && page.search.value.trim()) await runSearch();
  if (changed || update.run.outcome === "running") render();
  else renderHeader();
  if (update.cells.some((cell) => cell.id === state.selected)) await showDetail(state.selected);
}

async function refreshRunList() {
  const runs = await fetchJson("api/runs");
  const key  = JSON.stringify(runs);
  if (key !== state.runListKey) {
    state.runListKey = key;
    page["run-picker"].replaceChildren(...runs.map((run) => {
      const when   = new Date(run.started * 1000).toLocaleString();
      const option = element("option", "", `${run.playbook} · ${when} · ${run.outcome}`);
      option.value = run.id;
      return option;
    }));
  }

  if (!state.runId && runs.length) {
    const wanted = decodeURIComponent(location.hash.slice(1));
    resetRun(runs.some((run) => run.id === wanted) ? wanted : runs[0].id);
  }
  if (state.runId) page["run-picker"].value = state.runId;
}

async function runSearch() {
  const text    = page.search.value.trim();
  state.matches = text ? new Set(await fetchJson(runPath(`search?q=${encodeURIComponent(text)}`))) : null;
}

async function poll() {
  try {
    await refreshRunList();
    if (state.runId) await refreshRun();
    showMessage(null);
  } catch (error) {
    showMessage(`Cannot reach the viewer: ${error.message}`);
  }
  setTimeout(poll, state.run.outcome === "running" ? POLL_LIVE_MS : POLL_IDLE_MS);
}


// =============================================================================
// Events
// =============================================================================

function report(action) {
  return (...values) => Promise.resolve(action(...values)).catch((error) => showMessage(error.message));
}

function select(cellId) {
  state.selected = cellId;
  render();
  return showDetail(cellId);
}

function toggle(taskId) {
  const task = state.tasks.get(taskId);
  state.toggled.set(taskId, !isOpen(task, cellsOf(taskId)));
  render();
}

function connectControls() {
  for (const status of STATUSES) {
    const chip = element("button", status, status);
    chip.dataset.status = status;
    chip.addEventListener("click", () => {
      if (!state.statuses.delete(status)) state.statuses.add(status);
      render();
    });
    page["status-filter"].append(chip);
  }

  for (const tab of document.querySelectorAll("[data-view]")) {
    tab.addEventListener("click", () => { state.view = tab.dataset.view; render(); });
  }

  page.main.addEventListener("click", report((event) => {
    const target = event.target.closest("[data-cell], [data-task]");
    if (!target) return undefined;
    return target.dataset.cell ? select(target.dataset.cell) : toggle(target.dataset.task);
  }));
  page.detail.addEventListener("click", (event) => {
    if (event.target.closest("[data-close]")) { closeDetail(); render(); }
  });
  page["run-picker"].addEventListener("change", report(async () => {
    resetRun(page["run-picker"].value);
    await refreshRun();
  }));
  page["host-filter"].addEventListener("input", render);

  let pending;
  page.search.addEventListener("input", () => {
    clearTimeout(pending);
    pending = setTimeout(report(async () => { await runSearch(); render(); }), SEARCH_DELAY_MS);
  });
}


// =============================================================================
// Entry Point
// =============================================================================

connectControls();
poll();
