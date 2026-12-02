// One line of the log as page elements, shared by the run page and the full log page.

// =============================================================================
// Imports
// =============================================================================

import { element, setClass, setText }    from "./dom.js";
import { splitLine }                     from "./logic.js";
import { setStatusShape, statusShape }   from "./shapes.js";


// =============================================================================
// Core logic
// =============================================================================

export function createLine(tag) {
  const line = element(tag, "log-line");
  const text  = element("span", "text-part");
  const words = element("span", "words");
  words.append(element("span", "lead"), element("span", "who"), element("span"));
  text.append(words, element("span", "said"));
  line.append(element("span", "number"), statusShape(null), text, element("span", "right"));
  return line;
}

// The number column is as wide as the highest number needs, and no wider.
export function fitNumbers(container, highest) {
  const digits = String(Math.max(highest, 10)).length;
  if (container.style.getPropertyValue("--digits") !== String(digits)) container.style.setProperty("--digits", String(digits));
}

// Ansible pads headings with asterisks, which carry nothing on a page that has headings.
export function plainHeading(text) {
  return text.replace(/ \*+$/, "");
}

const PROBLEMS = new Set(["failed", "unreachable"]);

// ``kind`` is given for a heading shown as a name, and is set quietly before it. Output that the
// log's own text leaves out is shown beside it, set apart so that the two are
// not mistaken for each other.
export function updateLine(line, { number, text, kind, output, shape, status, right, className }) {
  const [numberNode, shapeNode, textNode, rightNode] = line.children;
  const [words, said] = textNode.children;
  setText(numberNode, String(number));
  setStatusShape(shapeNode, shape ?? null);
  const [lead, who, rest] = words.children;
  const parts = kind === undefined ? splitLine(status ? text : "") : { lead: kind, host: "", rest: text };
  setText(lead, parts.lead);
  setText(who,  parts.host);
  setText(rest, status || kind !== undefined ? parts.rest : text);
  setClass(words, `words ${status ?? ""}`);
  setText(said, output ? `→ ${output}` : "");
  setText(rightNode, right ?? "");
  setClass(line, `log-line ${className} ${PROBLEMS.has(status) ? "problem" : ""}`.trimEnd());
}
