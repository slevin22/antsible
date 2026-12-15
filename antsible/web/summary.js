// The summary column: what matters, what each host is doing, and how it adds up.

// =============================================================================
// Imports
// =============================================================================

import { element, formatSeconds, hostButton, setClass, setText, syncChildren } from "./dom.js";
import { elapsed, plural }                                                     from "./format.js";
import { attentionItems, countStatuses, groupActivities, headline, hostActivity, hostProgress,
         latestOutput, longestTasks, markers, ringParts, shortHosts } from "./logic.js";
import { arch, attentionShape, halfRing, setArch, statusShape, timeDrawing }   from "./shapes.js";
import { cellsOfHost, cellsOfTask, currentPlay, serverNow, state, taskName }   from "./state.js";


// =============================================================================
// Constants
// =============================================================================

const MAX_LISTED_HOSTS = 12;
const MAX_LABELLED     = 8;
const CROWDED          = 0.16;
const LONGEST_SHOWN    = 5;
const OUTCOME_TEXT     = { running: "Running", finished: "Finished", interrupted: "Interrupted" };
const STATE_TEXT       = { waiting: "waiting", stopped: "stopped", done: "finished", running: "running" };
const STATE_MARK       = { waiting: "◦", stopped: "✗", done: "✓", running: "▸" };
const KIND_TEXT        = { slow: "slow", continued: "failed, host continued" };
const HANDLED          = new Set(["continued", "ignored"]);
// The key of the totals' legend among its lines; no host is named with a line break.
const LEGEND_KEY       = "legend\n";
const TOTAL_COLUMNS    = [["ok", ["ok"]], ["changed", ["changed"]],
                          ["failed", ["failed", "unreachable", "interrupted"]],
                          ["ignored", ["ignored"]], ["skipped", ["skipped"]]];


// =============================================================================
// Reading
// =============================================================================

function readHosts() {
  const play = currentPlay();
  const short = shortHosts(play?.hosts ?? []);
  return (play?.hosts ?? []).map((host) => {
    const cells = cellsOfHost(host).filter((cell) => cell.play === play.id);
    return { name: short.get(host), host, short: short.get(host), cells,
             ...hostActivity(cellsOfHost(host), state.run, { play, now: serverNow(), cellsOfHost }),
             ...hostProgress(cells, play.order) };
  });
}

function readAttention() {
  const context = { run: state.run, now: serverNow(), cellsOfHost, cellsOfTask };
  return attentionItems([...state.cells.values()], context);
}

// Ignored failures of one task are one line, since they were expected together.
function attentionLines(items) {
  const lines = new Map();
  for (const item of items) {
    const key = item.kind === "ignored" ? `ignored ${item.cell.task}` : `${item.kind} ${item.cell.id}`;
    if (!lines.has(key)) lines.set(key, { ...item, key, count: 0 });
    lines.get(key).count += 1;
  }
  return [...lines.values()];
}


// =============================================================================
// Headline
// =============================================================================

function renderHeadline(page, attention, hosts) {
  const { outcome, ansible } = state.run;
  const found = headline(state.run, attention, hosts.length);
  const said = state.replaySpeed ? `Replaying ${Math.round(state.replaySpeed)}×` : OUTCOME_TEXT[outcome] ?? "";
  setText(page["run-state"], `${said} ${elapsed(state.run)}`);
  setClass(page["run-state"], outcome ?? "");
  setText(page["run-version"], ansible ? ` · ansible-core ${ansible}` : "");
  setText(page.headline, state.runId ? found.text : state.waitingFor ?? "No runs yet");
  setText(page["strip-headline"], page.headline.textContent);
  setText(page.reason, found.cell ? found.cell.summary || taskName(found.cell) : "");
  page.reason.hidden         = !found.cell;
  page["main-button"].hidden = !found.cell;
  if (found.cell) page["main-button"].dataset.goto = found.cell.id;
  return found.cell;
}


// =============================================================================
// Now
// =============================================================================

function createHostLine(host) {
  const line = element("div", "now-line");
  const two  = element("span", "two");
  const what = element("button", "what");
  what.append(element("span", "ant"), element("span"));
  two.append(what, element("span", "output mono muted"));
  line.append(arch(), hostButton(host, "host cut"), two, element("span", "mono muted"));
  return line;
}

function updateHostLine(line, item) {
  const [progress, host, two, time] = line.children;
  setText(host, item.short);
  const [what, output]          = two.children;
  const running                 = item.state === "running";
  const text = running ? taskName(item.cell) : `${STATE_MARK[item.state]} ${STATE_TEXT[item.state]}`;
  setClass(line, `now-line ${item.state}`);
  setArch(progress, item.done, item.total, item.state,
          `${item.host} at task ${item.done} of ${item.total} seen so far`);
  what.firstElementChild.hidden = !running;
  setText(what.lastElementChild, text);
  what.title    = item.cell ? `${taskName(item.cell)}: show it in the log` : "Nothing to show in the log yet";
  what.disabled = !item.cell;
  if (item.cell) what.dataset.goto = item.cell.id;
  // A stopped host's reason is its failure, which the headline or the list below gives in full.
  setText(output, item.state === "stopped" ? taskName(item.cell)
    : latestOutput(item.cells)?.latest ?? "no output yet");
  setText(time, running ? elapsed(item.cell) : "");
}

function createGroupLine() {
  const line = element("div", "now-line grouped");
  line.append(element("span", "mono"), element("button", "what cut"), element("span", "mono muted"));
  return line;
}

function updateGroupLine(line, group) {
  const [count, what, time] = line.children;
  const running = group.state === "running";
  setClass(line, `now-line grouped ${group.state}`);
  setText(count, `${plural(group.hosts.length, "host")}`);
  setText(what, running ? state.tasks.get(group.key)?.name ?? "" : `${STATE_MARK[group.state]} ${STATE_TEXT[group.state]}`);
  what.disabled = !running;
  if (running) what.dataset.jump = group.key;
  what.title = running ? "Show this task in the log" : "";
  setText(time, group.oldest === null ? "" : formatSeconds(Math.max(0, serverNow() - group.oldest)));
  line.title = group.hosts.join(", ");
}

function renderNow(container, hosts) {
  if (hosts.length <= MAX_LISTED_HOSTS) {
    const byName = new Map(hosts.map((item) => [`host ${item.host}`, item]));
    syncChildren(container, [...byName.keys()], (key) => createHostLine(byName.get(key).host),
                 (line, key) => updateHostLine(line, byName.get(key)));
    return;
  }
  // In task order, so that a group keeps its place while its count changes.
  const places = new Map((currentPlay()?.order ?? []).map((id, index) => [id, index]));
  const sorted = groupActivities(hosts)
    .sort((a, b) => (places.get(a.key) ?? Infinity) - (places.get(b.key) ?? Infinity));
  const groups = new Map(sorted.map((group) => [`group ${group.key}`, group]));
  syncChildren(container, [...groups.keys()], createGroupLine,
               (line, key) => updateGroupLine(line, groups.get(key)));
}


// =============================================================================
// Attention
// =============================================================================

function createAttentionLine(line) {
  const node = element("button", "attention-line");
  node.append(attentionShape(line.kind), element("span", "mono"), element("span"));
  return node;
}

// The result in the headline is already as prominent as it can be, so it is not repeated here.
function renderAttention(section, title, container, items, headlineCell) {
  const rest  = items.filter(({ cell }) => cell !== headlineCell);
  const lines = new Map(attentionLines(rest).map((line) => [line.key, line]));
  section.hidden = !lines.size;
  setText(title, headlineCell ? "Also worth a look" : "Needs attention");
  syncChildren(container, [...lines.keys()], (key) => createAttentionLine(lines.get(key)), (node, key) => {
    const { cell, kind, count: hosts } = lines.get(key);
    const [, host, text]               = node.children;
    const note = kind === "slow" ? `${elapsed(cell)} so far` : KIND_TEXT[kind] ?? kind;
    setClass(node, HANDLED.has(kind) ? "attention-line handled" : "attention-line");
    setText(host, hosts > 1 ? `${hosts} hosts` : shortHosts(currentPlay()?.hosts ?? []).get(cell.host) ?? cell.host);
    setText(text, `${taskName(cell)}, ${note}`);
    node.title        = text.textContent;
    node.dataset.goto = cell.id;
  });
}


// =============================================================================
// Totals and ring
// =============================================================================

function createTotalsHead() {
  const head = element("div", "totals");
  head.append(element("span", "unseen", "Host"));
  for (const [name] of TOTAL_COLUMNS) {
    const column = element("span", "has-unseen");
    column.title = name;
    column.append(statusShape(name), element("span", "unseen", name));
    head.append(column);
  }
  return head;
}

// What each column's mark means, in words, under the table: the marks alone say nothing to
// someone who has not met them, and a tooltip is not there on a touch screen.
function createTotalsLegend() {
  const legend = element("p", "totals-legend small muted");
  for (const [name] of TOTAL_COLUMNS) {
    const item = element("span", "totals-key");
    item.append(statusShape(name), name);
    legend.append(item);
  }
  return legend;
}

function createTotalsLine() {
  const line = element("div", "totals");
  line.append(element("a", "cut"), ...TOTAL_COLUMNS.map(() => element("span")));
  return line;
}

function renderTotals(container, hosts) {
  const short = new Map(hosts.map((item) => [item.host, item.short]));
  const rows  = new Map(hosts.length <= MAX_LISTED_HOSTS
    ? hosts.map((item) => [item.host, cellsOfHost(item.host)])
    : [[`${hosts.length} hosts`, [...state.cells.values()]]]);
  syncChildren(container, ["head", ...rows.keys()].map((key) => `total ${key}`).concat(LEGEND_KEY),
    (key) => (key === "total head" ? createTotalsHead() : key === LEGEND_KEY ? createTotalsLegend() : createTotalsLine()),
    (line, key) => {
      if (key === "total head" || key === LEGEND_KEY) return;
      const name   = key.slice("total ".length);
      const counts = countStatuses(rows.get(name), state.run.outcome);
      const [label, ...columns] = line.children;
      setText(label, short.get(name) ?? name);
      label.title = short.has(name) ? `${name}: open its page` : name;
      if (short.has(name)) label.href = `host.html${location.search}#${encodeURIComponent(name)}`;
      else label.removeAttribute("href");
      TOTAL_COLUMNS.forEach(([column, statuses], index) => {
        const count = statuses.reduce((sum, status) => sum + counts[status], 0);
        setText(columns[index], String(count));
        setClass(columns[index], count === 0 ? "none" : column === "failed" ? "failed" : "");
      });
    });
}

function renderRing(block, hosts) {
  const parts = ringParts(hosts);
  const text  = parts.map(({ state: name, count }) => `${STATE_MARK[name]} ${count} ${STATE_TEXT[name]}`).join(", ");
  const title = `${plural(hosts.length, "host")}`;
  block.hidden = hosts.length <= MAX_LISTED_HOSTS;
  if (block.hidden || block.dataset.drawn === text) return;
  block.dataset.drawn = text;
  const words = element("p");
  words.append(element("b", "text", title), element("br"), text);
  block.replaceChildren(halfRing(parts, `${title}: ${text}`), words);
}


// =============================================================================
// Marker bar
// =============================================================================

function renderTrack(track, hosts) {
  const total  = hosts[0]?.total ?? 0;
  const groups = new Map(markers(hosts).map((group) => [group.key, group]));
  const few    = hosts.length <= MAX_LABELLED;
  let previous = null;
  track.hidden = !total || hosts.length <= MAX_LISTED_HOSTS;
  syncChildren(track, [...groups.keys()], () => {
    const mark = element("span", "mark");
    mark.append(element("b"));
    return mark;
  }, (mark, key) => {
    const group   = groups.get(key);
    const place   = total > 1 ? Math.max(0, group.done - 1) / (total - 1) : 0;
    const crowded = previous !== null && place - previous < CROWDED;
    const edge    = place < 0.04 ? "at-start" : place > 0.96 ? "at-end" : "";
    mark.style.left = `${(place * 100).toFixed(1)}%`;
    setClass(mark, `mark ${group.state} ${edge} ${crowded ? "crowded" : ""}`);
    setText(mark.firstElementChild, few ? group.hosts.join(" ") : String(group.hosts.length));
    mark.title = `${group.hosts.join(", ")}: task ${group.done} of ${total} seen so far`;
    previous   = crowded ? null : place;
  });
  track.setAttribute("aria-label", [...groups.values()].map((group) =>
    `${group.hosts.length > MAX_LABELLED ? `${group.hosts.length} hosts` : group.hosts.join(", ")} at task ${group.done} of ${total} seen so far`).join("; "));
}


// =============================================================================
// Time
// =============================================================================

function createTimeLine() {
  const line = element("button", "time-line");
  line.append(element("span", "mono"), element("span"));
  return line;
}

// Light the shape and the line at ``index`` in the list (null: none). The others fade, so the
// pair stands out by more than colour. ``flash`` brightens the shape once as it lights; a
// redraw of a running task's time passes false, so the light stays on without flashing again.
function lightTime(container, index, flash = true) {
  const [art, list] = container.children;
  container.dataset.lit = index ?? "";
  art.firstElementChild?.classList.toggle("has-lit", index !== null);
  for (const shape of art.querySelectorAll(".time-shape")) {
    const lit = shape.dataset.shape === String(index);
    shape.classList.toggle("lit", lit);
    shape.classList.toggle("steady", lit && !flash);
  }
  [...list.children].forEach((line, place) => line.classList.toggle("lit", place === index));
}

// Pointing at a line lights its shape, and pointing at a shape lights its line; a line with
// the keyboard's focus is lit too. Set up once, on the panel, so redraws keep it.
function linkTime(container) {
  if (container.dataset.linked !== undefined) return;
  container.dataset.linked = "";
  const placeOf = (target) => {
    const shape = target.closest(".time-shape");
    if (shape) return Number(shape.dataset.shape);
    const line = target.closest(".time-line");
    return line ? [...line.parentElement.children].indexOf(line) : null;
  };
  const show = (event) => {
    const index = placeOf(event.target);
    if (String(index ?? "") !== container.dataset.lit) lightTime(container, index);
  };
  container.addEventListener("pointerover", show);
  container.addEventListener("focusin", show);
  container.addEventListener("pointerleave", () => lightTime(container, null));
  container.addEventListener("focusout", () => lightTime(container, null));
}

export function renderTime(container) {
  const found = longestTasks([...state.tasks.values()], cellsOfTask, serverNow(), LONGEST_SHOWN);
  const [art, list] = container.children;
  linkTime(container);
  container.parentElement.hidden = !found.length;
  const key = found.map(({ seconds }) => seconds.toFixed(1)).join();
  if (found.length && art.dataset.drawn !== key) {
    art.dataset.drawn = key;
    art.replaceChildren(timeDrawing(found.map(({ seconds }) => seconds)));
    if (container.dataset.lit) lightTime(container, Number(container.dataset.lit), false);
  }
  // A shape is chosen like its line: it shows that task.
  for (const shape of art.querySelectorAll(".time-shape")) {
    shape.dataset.jump = found[Number(shape.dataset.shape)].task.id;
  }
  const byTask = new Map(found.map((item) => [item.task.id, item]));
  syncChildren(list, [...byTask.keys()], createTimeLine, (line, id) => {
    setText(line.firstElementChild, formatSeconds(byTask.get(id).seconds));
    setText(line.lastElementChild,  byTask.get(id).task.name);
    line.title        = byTask.get(id).task.name;
    line.dataset.jump = id;
  });
}


// =============================================================================
// Core logic
// =============================================================================

export function renderSummary(page) {
  const hosts     = readHosts();
  const attention = readAttention();
  const headlineCell = renderHeadline(page, attention, hosts);
  renderNow(page.now, hosts);
  renderAttention(page["attention-section"], page["attention-title"], page.attention, attention,
                  headlineCell);
  renderTotals(page.totals, hosts);
  renderRing(page["ring-block"], hosts);
  renderTrack(page.track, hosts);
  renderTime(page["time-content"]);
}
