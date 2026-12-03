// Asking before something that cannot be undone: a small dialog with a yes and a no. No is
// chosen by default, and Escape or clicking outside answers no.

// =============================================================================
// Imports
// =============================================================================

import { element } from "./dom.js";


// =============================================================================
// Core logic
// =============================================================================

// Resolves true only when the person chooses ``yes``.
export function confirmAction(question, detail, yes = "Yes", no = "No") {
  return new Promise((resolve) => {
    const dialog = element("dialog", "confirm-dialog");
    const words  = element("div", "confirm-words");
    words.append(element("h2", "", question), element("p", "small muted", detail));
    const accept = element("button", "button-danger", yes);
    const refuse = element("button", "button", no);
    const actions = element("div", "form-actions");
    actions.append(refuse, accept);
    dialog.append(words, actions);
    document.body.append(dialog);
    const answer = (value) => {
      dialog.close();
      dialog.remove();
      resolve(value);
    };
    accept.addEventListener("click", () => answer(true));
    refuse.addEventListener("click", () => answer(false));
    dialog.addEventListener("cancel", (event) => {
      event.preventDefault();
      answer(false);
    });
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) answer(false);
    });
    dialog.showModal();
    refuse.focus();
  });
}
