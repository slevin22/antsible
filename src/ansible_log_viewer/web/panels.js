// The two pinned panels: what is happening now, and what needs attention.

// =============================================================================
// Imports
// =============================================================================

import { element, formatSeconds, hostButton, setClass, setText, syncChildren } from "./dom.js";
import { attentionItems, groupActivities, hostActivity }                       from "./logic.js";
import { elapsed }                                                             from "./rows.js";
import { cellsOfHost, cellsOfTask, currentPlay, serverNow, state }             from "./state.js";


// =============================================================================
// Constants
// =============================================================================

const MAX_LISTED_HOSTS = 12;
const STATE_TEXT       = { waiting: "waiting", stopped: "stopped", done: "finished" };
const KIND_TEXT        = { slow: "slow", continued: "host continued" };


// =============================================================================
// Helpers
// =============================================================================

function taskName(cell) {
  return state.tasks.get(cell?.task)?.name ?? "";
}

function hostActivities() {
  return (currentPlay()?.hosts ?? []).map((host) =>
    ({ host, ...hostActivity(cellsOfHost(host), state.run) }));
}


// =============================================================================
// Now
// =============================================================================

function createHostLine(host) {
  const line = element("div", "now-line");
  line.append(hostButton(host), element("button", "what"), element("span", "time"));
  return line;
}

function updateHostLine(line, activity) {
  const [, what, time] = line.children;
  const running        = activity.state === "running";
  setClass(line, `now-line ${activity.state}`);
  setText(what, running ? taskName(activity.cell)
    : [STATE_TEXT[activity.state], taskName(activity.cell)].filter(Boolean).join(": "));
  what.disabled = !activity.cell;
  if (activity.cell) what.dataset.cell = activity.cell.id;
  setText(time, running ? elapsed(activity.cell, state.run.outcome) : "");
}

function createGroupLine() {
  const line = element("div", "now-line");
  line.append(element("span", "host"), element("span", "what"), element("span", "time"));
  return line;
}

function updateGroupLine(line, group) {
  const [count, what, time] = line.children;
  setClass(line, `now-line ${group.state}`);
  setText(count, `${group.hosts.length} host${group.hosts.length === 1 ? "" : "s"}`);
  setText(what,  group.state === "running" ? state.tasks.get(group.key)?.name ?? "" : STATE_TEXT[group.state]);
  setText(time,  group.oldest === null ? "" : formatSeconds(Math.max(0, serverNow() - group.oldest)));
  line.title = group.hosts.join(", ");
}

export function renderNow(container) {
  const activities = hostActivities();
  if (activities.length <= MAX_LISTED_HOSTS) {
    const byHost = new Map(activities.map((activity) => [activity.host, activity]));
    syncChildren(container, [...byHost.keys()].map((host) => `host ${host}`),
                 (key) => createHostLine(key.slice("host ".length)),
                 (line, key) => updateHostLine(line, byHost.get(key.slice("host ".length))));
    return;
  }
  const groups = new Map(groupActivities(activities).map((group) => [`group ${group.key}`, group]));
  syncChildren(container, [...groups.keys()], createGroupLine,
               (line, key) => updateGroupLine(line, groups.get(key)));
}


// =============================================================================
// Attention
// =============================================================================

function createAttentionLine(cellId) {
  const line = element("button", "attention-line");
  line.dataset.cell = cellId;
  line.append(element("span"), element("span", "host"), element("span", "what"));
  return line;
}

function updateAttentionLine(line, { cell, kind }) {
  const [label, host, what] = line.children;
  const handled = kind === "continued" || kind === "ignored";
  setClass(line,  `attention-line${handled ? " handled" : ""}`);
  setClass(label, kind === "continued" ? "failed" : kind);
  setText(label,  KIND_TEXT[kind] ?? kind);
  setText(host,   cell.host);
  setText(what,   [taskName(cell), cell.summary].filter(Boolean).join(": "));
}

export function renderAttention(container, title) {
  const context = { run: state.run, now: serverNow(), cellsOfHost, cellsOfTask };
  const items   = new Map(attentionItems([...state.cells.values()], context)
    .map((item) => [item.cell.id, item]));
  const serious = [...items.values()].filter(({ kind }) => !["continued", "ignored"].includes(kind));

  setText(title, serious.length ? `Needs attention (${serious.length})` : "Needs attention");
  setClass(title, serious.length ? "failed" : "");
  syncChildren(container, [...items.keys()], createAttentionLine,
               (line, id) => updateAttentionLine(line, items.get(id)));
}
