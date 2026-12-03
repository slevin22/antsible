// Tooltips for the buttons every form shares, by their words: the same words get the same
// tooltip everywhere, and a button drawn later (a form opened, a row added) gets one too. A
// button with its own title keeps it.

// =============================================================================
// Constants
// =============================================================================

const SHARED = {
  "Review and save":       "See the change to the file, then save it",
  "Edit the file as text": "Open the file in the code editor instead of the form",
  "Edit as text":          "Open the file in the code editor instead of the form",
  "Cancel":                "Leave without saving",
  "Back":                  "The step before",
  "Next":                  "The next step",
  "Remove":                "Take this row out; nothing is saved until you save",
  "Save":                  "Save this change",
  "Close":                 "Close this",
  "Wrap lines":            "Wrap long lines to the editor's width",
  "Visual editor":         "Back to the form or diagram for this file",
  "Columns…":              "Choose the columns this table shows; kept for you",
  "Show the file change":  "Show the lines of the file that change",
  "Keep it":               "Leave it as it is",
  "Start from an example": "Open the code editor with a complete example file, every setting shown",
  "Start from the example": "Put Antsible's example of this kind of file in the editor; Undo brings your text back",
};

// "Add a step", "Add an inventory": one more of that thing.
const ADDING = /^Add (?:a |an |another )?(.+)$/;
// "Edit org.yml as text": that file in the code editor.
const AS_TEXT = /^Edit (\S+) as text$/;


// =============================================================================
// Core logic
// =============================================================================

export function titleFor(text) {
  const words = text.replace(/\s+/g, " ").trim();
  if (SHARED[words]) return SHARED[words];
  const file = AS_TEXT.exec(words);
  if (file) return `Open ${file[1]} in the code editor instead of the form`;
  const adding = ADDING.exec(words);
  return adding ? `Add one more ${adding[1]}` : "";
}

function fill(root) {
  for (const button of root.querySelectorAll?.("button:not([title]), a.button:not([title])") ?? []) {
    if (button.getAttribute("aria-label")) continue;
    const title = titleFor(button.textContent);
    if (title) button.title = title;
  }
}

// Fill in shared tooltips now and whenever the page draws more.
export function startTooltips() {
  if (typeof document === "undefined" || typeof MutationObserver === "undefined") return;
  fill(document.body);
  new MutationObserver((changes) => {
    for (const change of changes) for (const node of change.addedNodes) if (node.nodeType === 1) fill(node.parentElement ?? node);
  }).observe(document.body, { childList: true, subtree: true });
}
