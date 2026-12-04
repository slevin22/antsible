// A pop-up over the page: what a table's row opens to show or change one thing, so the table
// stays where it was underneath. One per holder; it is a dialog in the page's top layer, with a
// Close button, closed by Escape as well. A click outside does not close it: a form half filled
// in is not lost to a stray click.

// =============================================================================
// Imports
// =============================================================================

import { element } from "./dom.js";


// =============================================================================
// Core logic
// =============================================================================

// Put ``content`` (an element already holding what is shown) in a pop-up labelled ``label``.
// ``closed()`` is called whenever it closes, however that came about. Returns
// { open(), close(), isOpen() }.
export function popup(content, { label = "", closed = () => {} } = {}) {
  const dialog = element("dialog", "popup");
  if (label) dialog.setAttribute("aria-label", label);
  const close = element("button", "popup-close", "×");
  close.type  = "button";
  close.title = "Close";
  close.setAttribute("aria-label", "Close");
  close.addEventListener("click", () => dialog.close());
  dialog.append(close, content);
  document.body.append(dialog);
  dialog.addEventListener("close", () => closed());
  return {
    open() {
      if (!dialog.open) dialog.showModal();
    },
    close() {
      if (dialog.open) dialog.close();
    },
    isOpen: () => dialog.open,
  };
}
