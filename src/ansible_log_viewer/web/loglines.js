// One line of the log as page elements, shared by the run page and the full log page.

// =============================================================================
// Imports
// =============================================================================

import { element, setClass, setText }    from "./dom.js";
import { setStatusShape, statusShape }   from "./shapes.js";


// =============================================================================
// Core logic
// =============================================================================

export function createLine(tag) {
  const line = element(tag, "log-line");
  line.append(element("span", "number"), statusShape(null), element("span", "words"),
              element("span", "right"));
  return line;
}

// Ansible pads headings with asterisks, which carry nothing on a page that has headings.
export function plainHeading(text) {
  return text.replace(/ \*+$/, "");
}

export function updateLine(line, { number, text, shape, status, right, className }) {
  const [numberNode, shapeNode, words, rightNode] = line.children;
  setText(numberNode, String(number));
  setStatusShape(shapeNode, shape ?? null);
  setText(words, text);
  setClass(words, `words ${status ?? ""}`);
  setText(rightNode, right ?? "");
  setClass(line, `log-line ${className}`);
}
