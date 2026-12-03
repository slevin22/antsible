// Everything known about one result.

// =============================================================================
// Imports
// =============================================================================

import { element, hostButton } from "./dom.js";
import { elapsed }             from "./format.js";
import { shownStatus }         from "./logic.js";
import { statusShape }         from "./shapes.js";
import { cellsOfTask, state }  from "./state.js";


// =============================================================================
// Constants
// =============================================================================

const OUTPUT_FIELDS = ["msg", "stdout", "stderr", "exception"];
const TITLES        = { msg: "Message", stdout: "Output", stderr: "Error output", exception: "Exception" };
const DUPLICATES    = new Set(["stdout_lines", "stderr_lines", "invocation", "diff", "results"]);
const FOLDED        = new Set(["Module arguments", "Debug output"]);


// =============================================================================
// Helpers
// =============================================================================

function asText(value) {
  return typeof value === "string" ? value : JSON.stringify(value, null, 2);
}

function block(title, text, note = "") {
  const node = element("details");
  node.open  = !FOLDED.has(title);
  node.append(element("summary", "", `${title}${note}`), element("pre", "", text));
  return node;
}

function diffText(diff) {
  return (Array.isArray(diff) ? diff : [diff]).map((part) =>
    part?.prepared ?? `--- before\n${part?.before ?? ""}\n+++ after\n${part?.after ?? ""}`).join("\n");
}

function statusWords(status) {
  const node = element("span", `where ${status}`);
  node.append(statusShape(status), status);
  return node;
}

function resultNodes(result) {
  const nodes = document.createDocumentFragment();
  for (const name of OUTPUT_FIELDS) {
    if (result[name]) nodes.append(block(TITLES[name], asText(result[name])));
  }
  if (result.diff && Object.keys(result.diff).length) nodes.append(block("Diff", diffText(result.diff)));

  const rest = Object.fromEntries(Object.entries(result).filter(([name]) =>
    !OUTPUT_FIELDS.includes(name) && !DUPLICATES.has(name) && !name.startsWith("_ansible_")));
  if (Object.keys(rest).length) nodes.append(block("Result", asText(rest)));
  if (result.invocation)        nodes.append(block("Module arguments", asText(result.invocation)));
  return nodes;
}

function loopNode(item) {
  const node = element("details");
  node.append(element("summary", item.status, `${item.status}: ${asText(item.label ?? "")}`),
              resultNodes(item.result));
  return node;
}

function peerNode(cell) {
  const status = shownStatus(cell, state.run.outcome);
  const node   = element("button", "peer");
  node.dataset.line = cell.id;
  node.title = cell.host;
  node.append(statusShape(status), element("span", "cut", cell.host), element("span", status, status),
              element("span", "muted", elapsed(cell)));
  return node;
}


// =============================================================================
// Core logic
// =============================================================================

export function resultNodesFor(detail) {
  const task   = state.tasks.get(detail.task);
  const status = shownStatus(detail, state.run.outcome);
  const head   = element("div", "result-head");
  const close  = element("button", "chip", "Close");
  close.dataset.close = "result";
  head.append(element("h2", "grow", task?.name ?? ""), close);

  const where = element("p", "where");
  const page = element("a", "small", "Host page");
  page.href  = `host.html${location.search}#${encodeURIComponent(detail.host)}`;
  page.title = `${detail.host}: its runs, latest results, facts and inventories`;
  where.append(hostButton(detail.host), statusWords(status), page);
  if (detail.delegated) where.append(element("span", "muted", `on ${detail.delegated}`));

  const code  = detail.result.rc === undefined ? "" : ` · rc ${detail.result.rc}`;
  const nodes = [head, where,
    element("p", "mono muted", `${elapsed(detail)}${code} · ${task?.action ?? ""} · ${task?.path ?? ""}`)];

  if (detail.included.length) nodes.push(block("Included files", detail.included.join("\n")));
  if (detail.loop.length) {
    nodes.push(element("h3", "section-title", `Loop items (${detail.loop.length})`), ...detail.loop.map(loopNode));
  }
  nodes.push(resultNodes(detail.result));
  if (detail.status === "running" && !detail.loop.length) {
    nodes.push(element("p", "muted", "No output until the task finishes."));
  }
  if (detail.debug.length) {
    nodes.push(block("Debug output", detail.debug.join("\n"), ` (${detail.debug.length} lines)`));
  }
  const hosts = state.plays.get(task?.play)?.hosts ?? [];
  const peers = cellsOfTask(detail.task).sort((a, b) => hosts.indexOf(a.host) - hosts.indexOf(b.host));
  nodes.push(element("h3", "section-title", "This task on every host"), ...peers.map(peerNode));
  return nodes;
}
