// A config change shown the plain way first: what it does, in words, then the file's own
// difference folded under "Show the file change" (open from the start for people who chose that
// in Profile).

// =============================================================================
// Imports
// =============================================================================

import { element } from "./dom.js";


// =============================================================================
// Core logic
// =============================================================================

let showDiff = null;

// Whether this person wants the file change open from the start (Profile, show_diff).
export async function opensDiff() {
  if (showDiff === null) {
    showDiff = fetch("api/preferences").then((reply) => (reply.ok ? reply.json() : {}))
      .then((found) => Boolean(found.options?.show_diff)).catch(() => false);
  }
  return showDiff;
}

// The change in words, or nothing when there are none to say.
export function summaryList(lines) {
  if (!lines?.length) return null;
  const list = element("ul", "change-summary");
  list.append(...lines.map((line) => element("li", "", line)));
  return list;
}

// The file's own difference, folded.
export function diffFold(rows, open) {
  const fold = element("details", "diff-fold");
  fold.open = open;
  fold.append(element("summary", "small", "Show the file change"), ...rows);
  return fold;
}
