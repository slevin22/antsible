// {{ }} in a text field: a line under it saying what it becomes (or why it cannot), and a { }
// button that lists what can be read there and puts the chosen name in at the cursor.

// =============================================================================
// Imports
// =============================================================================

import { element, setText } from "./dom.js";
import { send }             from "./session.js";


// =============================================================================
// Constants
// =============================================================================

const WAIT_MS = 400;


// What {{ now.* }} reads, wherever it may be used.
export const NOW_NAMES = ["now.date", "now.time", "now.weekday", "now.iso"];


// =============================================================================
// Core logic
// =============================================================================

// Give ``field`` (an input or textarea inside its label) a preview and a { } list. ``ask()``
// gives what the server fills it for: {org, project?, template?, answers?}; ``names`` (a list)
// replaces the server's list where the server does not fill the text itself.
export function attachFill(field, ask, names = null) {
  const holder = field.closest(".form-field") ?? field.parentElement;
  const line   = element("span", "small fill-preview");
  line.hidden  = true;
  line.setAttribute("aria-live", "polite");
  const open   = element("button", "button fill-names", "{ }");
  open.type    = "button";
  open.title   = "What {{ }} can read here; choose one to put it in";
  open.setAttribute("aria-label", open.title);
  const list   = element("div", "fill-list");
  list.hidden  = true;
  list.setAttribute("role", "menu");
  let known = names ?? [];
  let timer = null;

  function insert(name) {
    const at = field.selectionStart ?? field.value.length;
    field.value = `${field.value.slice(0, at)}{{ ${name} }}${field.value.slice(field.selectionEnd ?? at)}`;
    field.dispatchEvent(new Event("input", { bubbles: true }));
    list.hidden = true;
    field.focus();
  }

  function drawList() {
    list.replaceChildren(...(known.length ? known.map((name) => {
      const item = element("button", "mono", name);
      item.type = "button";
      item.setAttribute("role", "menuitem");
      item.addEventListener("click", () => insert(name));
      return item;
    }) : [element("p", "small muted", "Nothing to read here.")]));
  }

  async function check() {
    const text = field.value;
    if (!text.includes("{{")) {
      line.hidden = true;
      return;
    }
    if (names) {
      line.hidden = false;
      setText(line, "Filled in when it runs.");
      return;
    }
    const result = await send("api/fill/preview", { ...ask(), text });
    if (!result.ok) return;
    known = result.body.names;
    line.hidden = false;
    line.className = `small fill-preview${result.body.error ? " failed" : ""}`;
    setText(line, result.body.error || `Becomes: ${result.body.text || "(nothing)"}`);
  }

  open.addEventListener("click", async () => {
    if (!names && !known.length) {
      const result = await send("api/fill/preview", { ...ask(), text: "" });
      if (result.ok) known = result.body.names;
    }
    drawList();
    list.hidden = !list.hidden;
  });
  list.addEventListener("keydown", (event) => {
    if (event.key === "Escape") { list.hidden = true; open.focus(); }
  });
  document.addEventListener("click", (event) => {
    if (!list.hidden && !list.contains(event.target) && event.target !== open) list.hidden = true;
  });
  field.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(() => check().catch(() => {}), WAIT_MS);
  });
  holder.append(open, line, list);
  check().catch(() => {});
}
