// Asking before something that cannot be undone: a small dialog with a yes and a no. No is
// chosen by default, and Escape or clicking outside answers no.

// =============================================================================
// Imports
// =============================================================================

import { element } from "./dom.js";


// =============================================================================
// Core logic
// =============================================================================

// Resolves true only when the person chooses ``yes``. With ``mustType``, yes stays off until
// that text is typed exactly, for things that cannot be undone and take a lot with them (it may
// be { text, prompt } to ask for something other than a name). With ``yes`` null there is only
// ``no``: telling why something will not be done.
export function confirmAction(question, detail, yes = "Yes", no = "No", danger = true, mustType = "") {
  const typing = typeof mustType === "string" ? { text: mustType, prompt: "To confirm, type its name:" } : mustType;
  mustType = typing.text;
  return new Promise((resolve) => {
    const dialog = element("dialog", "confirm-dialog");
    const words  = element("div", "confirm-words");
    // ``detail`` is a sentence, or nodes laying out what the action will do.
    words.append(element("h2", "", question),
                 typeof detail === "string" ? element("p", "small muted", detail) : detail);
    const accept = element("button", danger ? "button-danger" : "button-primary", yes);
    const refuse = element("button", "button", no);
    const actions = element("div", "form-actions");
    actions.append(...(yes === null ? [refuse] : [refuse, accept]));
    dialog.append(words);
    if (mustType) {
      const typed = element("input", "field");
      typed.autocomplete = "off";
      typed.spellcheck   = false;
      typed.setAttribute("aria-label", `Type ${mustType} to confirm`);
      const label = element("label", "form-field confirm-typed");
      label.append(element("span", "name", typing.prompt), element("span", "mono", mustType), typed);
      accept.disabled = true;
      typed.addEventListener("input", () => { accept.disabled = typed.value !== mustType; });
      typed.addEventListener("keydown", (event) => {
        if (event.key === "Enter" && !accept.disabled) answer(true);
      });
      dialog.append(label);
    }
    dialog.append(actions);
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
      // A link in the words (to what still uses a thing, say) leaves the question unanswered.
      if (event.target === dialog || event.target.closest("a[href]")) answer(false);
    });
    dialog.showModal();
    (dialog.querySelector(".confirm-typed input") ?? refuse).focus();
  });
}
