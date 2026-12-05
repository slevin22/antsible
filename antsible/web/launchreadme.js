// The Launch page's readme panel: the playbook's readme beside the template, so it can be read
// while the survey is filled in. The panel engine gives it a fold button, a handle and (on a
// phone) a tab; this adds what it shows, an Edit button where the readme may be written, and a
// Fullscreen toggle that fills the window (Escape goes back). The template's panel comes first:
// when it would be narrower than MIN_CENTER_PX, the readme folds to a strip by itself, and the
// strip opens it as a pop-up over the page (Close, Escape or a click outside puts it back).

// =============================================================================
// Imports
// =============================================================================

import { setText }       from "./dom.js";
import { readmeContent } from "./readme.js";


// =============================================================================
// Constants
// =============================================================================

// The narrowest the template's panel may be before the readme gives way.
const MIN_CENTER_PX = 560;
// Room it must win back before the readme stands beside it again, so it does not flicker.
const SPARE_PX      = 32;
const STRIP_PX      = 40;
// Phones show the readme as a tab instead (phone.js).
const PHONE         = "(max-width: 56.19em)";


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
  const open  = part("readme-open");
  const close = part("readme-close");
  const centre = document.getElementById("launch-panel");
  const phone  = matchMedia(PHONE);
  let editing = null;
  // The readme's width when it stands open beside the template, to know when it fits again.
  let openWidth = 0;

  function fullscreen(on) {
    panel.classList.toggle("readme-wide", on);
    wide.setAttribute("aria-pressed", String(on));
    setText(wide, on ? "Exit fullscreen" : "Fullscreen");
    if (on) wide.focus();
  }

  function popUp(on) {
    panel.classList.toggle("readme-pop", on);
    close.hidden = !on;
    if (on) close.focus();
    else if (panel.classList.contains("readme-tight")) open.focus();
  }

  // Short of room: fold to a strip, or stand beside the template again once it fits. Not while
  // it is a pop-up or fullscreen (it is out of the page then), nor when folded by its own button.
  function fit() {
    if (panel.hidden || panel.classList.contains("readme-pop") || panel.classList.contains("readme-wide")) return;
    const tight = panel.classList.contains("readme-tight");
    if (phone.matches || panel.classList.contains("panel-collapsed")) {
      if (tight) panel.classList.remove("readme-tight");
      return;
    }
    const room = centre.getBoundingClientRect().width;
    if (!tight) {
      openWidth = panel.getBoundingClientRect().width;
      if (room < MIN_CENTER_PX) panel.classList.add("readme-tight");
    } else if (room - ((openWidth || 416) - STRIP_PX) >= MIN_CENTER_PX + SPARE_PX) {
      panel.classList.remove("readme-tight");
      // Measured again open: if it still does not fit (its width changed), it folds back.
      if (centre.getBoundingClientRect().width < MIN_CENTER_PX) panel.classList.add("readme-tight");
    }
  }
  // The window, and the template's panel (the list beside it resized or folded, say).
  const watcher = new ResizeObserver(() => requestAnimationFrame(fit));
  watcher.observe(panel.parentElement);
  watcher.observe(centre);
  phone.addEventListener("change", () => {
    popUp(false);
    fit();
  });

  wide.addEventListener("click", () => fullscreen(!panel.classList.contains("readme-wide")));
  open.addEventListener("click", () => popUp(true));
  close.addEventListener("click", () => popUp(false));
  panel.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    if (panel.classList.contains("readme-wide")) {
      event.stopPropagation();
      fullscreen(false);
      wide.focus();
    } else if (panel.classList.contains("readme-pop")) {
      event.stopPropagation();
      popUp(false);
    }
  });
  // A click elsewhere on the page puts the pop-up back (not one in a dialog it opened).
  document.addEventListener("pointerdown", (event) => {
    if (!panel.classList.contains("readme-pop") || panel.classList.contains("readme-wide")) return;
    if (panel.contains(event.target) || event.target.closest?.("dialog")) return;
    popUp(false);
  });
  edit.addEventListener("click", () => editing?.());

  return {
    hide() {
      fullscreen(false);
      popUp(false);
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
      requestAnimationFrame(fit);
    },
  };
}
