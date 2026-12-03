// How every search box matches. By default each word typed must be found: a plain word anywhere
// in the text, a word with * or ? as a wildcard pattern against one of the text's own words
// (web* finds web01; *.prod finds db1.prod). The .* toggle beside a box makes what is typed one
// regular expression instead. Letter case never matters. routes/runs.py matches the same way.

// =============================================================================
// Imports
// =============================================================================

import { element } from "./dom.js";


// =============================================================================
// Helpers
// =============================================================================

const WILDCARD = /[*?]/;

// A wildcard pattern as a regular expression matching one whole word.
function globRegex(word) {
  const body = word.split("").map((character) => (character === "*" ? "[^\\s]*" : character === "?" ? "[^\\s]"
    : character.replace(/[.+^${}()|[\]\\]/g, "\\$&"))).join("");
  return new RegExp(`^${body}$`, "i");
}


// =============================================================================
// Core logic
// =============================================================================

// A test for ``query``: (text) => true when the text matches. ``regex`` reads the query as a
// regular expression. A regular expression that cannot be read matches nothing, and the test
// carries the reason as ``problem``.
export function matcher(query, { regex = false } = {}) {
  const typed = String(query ?? "").trim();
  if (!typed) return Object.assign(() => true, { problem: "", empty: true });
  if (regex) {
    let pattern;
    try {
      pattern = new RegExp(typed, "i");
    } catch (error) {
      return Object.assign(() => false, { problem: `Not a regular expression: ${error.message}`, empty: false });
    }
    return Object.assign((text) => pattern.test(String(text ?? "")), { problem: "", empty: false });
  }
  const tests = typed.toLowerCase().split(/\s+/).map((word) => {
    if (!WILDCARD.test(word)) return (text, lower) => lower.includes(word);
    const pattern = globRegex(word);
    return (text) => text.split(/\s+/).some((piece) => pattern.test(piece));
  });
  return Object.assign((text) => {
    const plain = String(text ?? "");
    const lower = plain.toLowerCase();
    return tests.every((test) => test(plain, lower));
  }, { problem: "", empty: false });
}

// The .* toggle for a search box: placed after ``input``, it switches the box between wildcards
// and a regular expression and calls ``change()``; ``mode()`` says which is on. The box shows
// a regular expression it cannot read.
export function regexToggle(input, change) {
  const toggle = element("button", "regex-toggle", ".*");
  toggle.type  = "button";
  toggle.title = "Match a regular expression instead of words and wildcards (* and ?)";
  toggle.setAttribute("aria-pressed", "false");
  toggle.setAttribute("aria-label", "Regular expression");
  toggle.addEventListener("click", () => {
    toggle.setAttribute("aria-pressed", String(toggle.getAttribute("aria-pressed") !== "true"));
    change();
  });
  // The box and its toggle sit side by side, wherever the box is.
  if (!input.parentElement?.classList.contains("search-with-toggle")) {
    const line = element("span", "search-with-toggle");
    input.replaceWith(line);
    line.append(input);
  }
  input.after(toggle);
  const regex = () => toggle.getAttribute("aria-pressed") === "true";
  return {
    toggle, regex,
    // The test for what the box holds now, marking the box when it cannot be read.
    test(query = input.value) {
      const found = matcher(query, { regex: regex() });
      input.setCustomValidity?.(found.problem);
      input.title = found.problem || input.dataset.title || "";
      return found;
    },
  };
}
