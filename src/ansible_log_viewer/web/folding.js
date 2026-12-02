// Areas that can be folded away, remembered in this browser. The headline and the log cannot be.

// =============================================================================
// Constants
// =============================================================================

const STORAGE = "antsible-folded";

const folded = new Set(readStored());


// =============================================================================
// Helpers
// =============================================================================

function readStored() {
  try {
    const stored = JSON.parse(localStorage.getItem(STORAGE) ?? "[]");
    return Array.isArray(stored) ? stored.filter((name) => /^[a-z]+$/.test(name)) : [];
  } catch {
    return [];
  }
}

function remember() {
  try {
    localStorage.setItem(STORAGE, JSON.stringify([...folded]));
  } catch {
    // The choice still applies to this page; it just will not be remembered.
  }
}


// =============================================================================
// Core logic
// =============================================================================

// The stylesheet hides areas by this attribute, so nothing flashes open before scripts finish.
export function applyFolding() {
  document.body.dataset.folded = [...folded].join(" ");
  for (const button of document.querySelectorAll("[data-fold-area]")) {
    const open  = !folded.has(button.dataset.foldArea);
    const title = `${open ? "Hide" : "Show"} ${button.dataset.foldName}`;
    button.setAttribute("aria-expanded", String(open));
    button.title = title;
    if (!button.textContent.trim()) button.setAttribute("aria-label", title);
  }
}

export function toggleArea(name) {
  if (!folded.delete(name)) folded.add(name);
  remember();
  applyFolding();
}
