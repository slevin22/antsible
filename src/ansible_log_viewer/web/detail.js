// The details of one result.

// =============================================================================
// Imports
// =============================================================================

import { element }     from "./dom.js";
import { shownStatus } from "./logic.js";
import { state }       from "./state.js";


// =============================================================================
// Constants
// =============================================================================

const OUTPUT_FIELDS = ["msg", "stdout", "stderr", "exception"];
const DUPLICATES    = new Set(["stdout_lines", "stderr_lines", "invocation", "diff", "results"]);


// =============================================================================
// Helpers
// =============================================================================

function asText(value) {
  return typeof value === "string" ? value : JSON.stringify(value, null, 2);
}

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


// =============================================================================
// Core logic
// =============================================================================

export function detailNodes(detail) {
  const task   = state.tasks.get(detail.task);
  const status = shownStatus(detail, state.run.outcome);
  const head   = element("div", "detail-head");
  const close  = element("button", "", "Close");
  close.dataset.close = "true";
  head.append(element("h3", "", task?.name ?? ""), close);

  const host  = detail.delegated ? `${detail.host} → ${detail.delegated}` : detail.host;
  const nodes = [
    head,
    element("p", status,      `${host}: ${status}`),
    element("p", "task-meta", `${task?.action ?? ""}  ${task?.path ?? ""}`),
  ];
  if (detail.included.length) nodes.push(block("included", detail.included.join("\n")));
  if (detail.loop.length)     nodes.push(element("h4", "", "Loop items"), ...detail.loop.map(loopNode));
  nodes.push(resultNodes(detail.result));
  if (detail.debug.length) {
    nodes.push(folded(`Debug output (${detail.debug.length} lines)`, detail.debug.join("\n")));
  }
  return nodes;
}
