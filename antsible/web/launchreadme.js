// The Launch page's readme panel: the playbook's readme beside the template, so it can be read
// while the survey is filled in. The panel engine gives it a fold button, a handle and (on a
// phone) a tab; this adds what it shows, an Edit button where the readme may be written, and a
// Fullscreen toggle that fills the window (Escape goes back).

// =============================================================================
// Imports
// =============================================================================

import { setText }       from "./dom.js";
import { readmeContent } from "./readme.js";


// =============================================================================
// Core logic
// =============================================================================

// ``panel`` is #readme-panel. Returns ``show(found, edit)`` (found is api/playbook's ``readme``;
// edit opens the editor) and ``hide()``.
export function readmePanel(panel) {
  const part  = (id) => panel.querySelector(`#${id}`);
  const title = part("readme-title");
  const where = part("readme-where");
  const body  = part("readme-body");
  const edit  = part("readme-edit");
  const wide  = part("readme-wide");
  let editing = null;

  function fullscreen(on) {
    panel.classList.toggle("readme-wide", on);
    wide.setAttribute("aria-pressed", String(on));
    setText(wide, on ? "Exit fullscreen" : "Fullscreen");
    if (on) wide.focus();
  }

  wide.addEventListener("click", () => fullscreen(!panel.classList.contains("readme-wide")));
  panel.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || !panel.classList.contains("readme-wide")) return;
    event.stopPropagation();
    fullscreen(false);
    wide.focus();
  });
  edit.addEventListener("click", () => editing?.());

  return {
    hide() {
      fullscreen(false);
      panel.hidden = true;
      editing = null;
      body.replaceChildren();
    },
    // Nothing to show (no readme, and none may be written): the panel is not there.
    show(found, change) {
      if (!found || (found.kind === "new" && !found.writable)) {
        this.hide();
        return;
      }
      setText(title, found.kind === "folder" ? "Readme of its folder" : "Readme");
      setText(where, found.kind === "new" ? "" : found.path);
      where.title = found.writable ? "" : found.why ?? "";
      editing = found.writable ? change : null;
      edit.hidden = !found.writable;
      setText(edit, found.kind === "new" ? "Add a readme" : "Edit readme");
      body.replaceChildren(...(found.kind === "new"
        ? [Object.assign(document.createElement("p"), { className: "muted", textContent: "This playbook has no readme yet." })]
        : readmeContent(found.text)));
      panel.hidden = false;
    },
  };
}
