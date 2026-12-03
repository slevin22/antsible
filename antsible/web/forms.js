// Small pieces every form is built from, so that fields look and line up the same everywhere:
// a label with its control and a help line (always present, so rows of fields line up), text
// boxes, choices, and check boxes.

// =============================================================================
// Imports
// =============================================================================

import { element } from "./dom.js";


// =============================================================================
// Core logic
// =============================================================================

// A field: its name, the control, and a line of help (empty when there is none, so fields in
// a row stay level).
// A control that is itself several (a list of ticks, a picker beside a tick) is named by a
// group instead: a label around other labels would send every click to its first box.
const ONE_CONTROL = new Set(["INPUT", "SELECT", "TEXTAREA", "BUTTON"]);
let groups = 0;

export function labelled(text, control, help = "", { required = false } = {}) {
  if (ONE_CONTROL.has(control.tagName)) {
    const label = element("label", "form-field");
    if (required && control.tagName !== "BUTTON") control.setAttribute("aria-required", "true");
    label.append(fieldName(text, required), control, element("span", "help", help));
    return label;
  }
  const group = element("div", "form-field grouped");
  const name  = fieldName(text, required);
  name.id     = `field-group-${++groups}`;
  if (required) name.append(element("span", "unseen", ` (${REQUIRED_NOTE.toLowerCase()})`));
  group.setAttribute("role", "group");
  group.setAttribute("aria-labelledby", name.id);
  group.append(name, control, element("span", "help", help));
  return group;
}

// A field's name. A field that must be filled in ends in a star, which says so when pointed at.
// The star is hidden from screen readers: a single control carries aria-required instead, and a
// group, which cannot, has the word in its name.
export const REQUIRED_NOTE = "Required";

export function fieldName(text, required = false) {
  const name = element("span", "name", text);
  if (required) name.append(requiredMark());
  return name;
}

export function requiredMark() {
  const mark = element("span", "required-mark", "*");
  mark.title = REQUIRED_NOTE;
  mark.setAttribute("aria-hidden", "true");
  return mark;
}

// A text box. ``options`` may give an accessible ``label``, a ``list`` (datalist id) and a
// ``type`` (email, search…).
export function input(value, placeholder = "", { label = "", list = "", type = "" } = {}) {
  const box = element("input", "field");
  if (type) box.type = type;
  box.value = value ?? "";
  box.placeholder = placeholder;
  box.spellcheck = false;
  if (label) box.setAttribute("aria-label", label);
  if (list) box.setAttribute("list", list);
  return box;
}

// A box for a new folder or file name. Capitals and spaces are turned, as they are typed, into
// lowercase and underscores (the names Antsible accepts), and the help line says why. Wrap the
// box before adding other listeners, so theirs see the changed name.
export const FOLDER_NAME_NOTE = "Made lowercase, spaces as _: names have no capitals or spaces";

// The name Antsible would accept for what was typed: lowercase, with _ for spaces.
export const folderNameFor = (text) => text.toLowerCase().replace(/\s/g, "_");

export function folderName(box) {
  box.autocapitalize = "none";
  box.addEventListener("input", () => {
    const help = box.parentElement?.querySelector(":scope > .help");
    const wanted = folderNameFor(box.value);
    if (wanted !== box.value) {
      const at = box.selectionStart;
      box.value = wanted;
      box.setSelectionRange(at, at);
      if (help) {
        help.dataset.usual ??= help.textContent;
        help.textContent = FOLDER_NAME_NOTE;
        help.classList.add("changed");
      }
    } else if (help && !box.value && help.dataset.usual !== undefined) {
      help.textContent = help.dataset.usual;
      help.classList.remove("changed");
    }
  });
  return box;
}

// A list to choose from: ``options`` are [value, text] pairs.
export function choice(options, value, label = "") {
  const box = element("select", "field");
  for (const [key, text] of options) {
    const option = element("option", "", text);
    option.value = key;
    box.append(option);
  }
  box.value = value;
  if (label) box.setAttribute("aria-label", label);
  return box;
}

// A compact check box with its words, for rows of them.
export function tick(text, checked, change) {
  const box = element("input");
  box.type = "checkbox";
  box.checked = Boolean(checked);
  box.addEventListener("change", () => change(box.checked));
  const label = element("label", "tick");
  label.append(box, element("span", "", text));
  return label;
}

// A check box laid out as a field, with a line of help.
export function checkField(text, checked, change, help = "") {
  const box = element("input");
  box.type = "checkbox";
  box.checked = Boolean(checked);
  box.addEventListener("change", () => change(box.checked));
  const label = element("label", "form-field bool");
  label.append(box, element("span", "name", text), element("span", "help", help));
  return label;
}


// Ticks that share a row with fields sit level with the fields' boxes (beside-fields): worked
// out after layout, whenever forms change or the window is resized.
let aligning = 0;
function alignTicks() {
  aligning = 0;
  for (const tickHolder of document.querySelectorAll(".form-field.bool, .ticks")) {
    const row = tickHolder.parentElement;
    if (!row) continue;
    const top = tickHolder.offsetTop;
    const beside = [...row.children].some((other) => other !== tickHolder && other.matches(".form-field:not(.bool)")
      && Math.abs(other.offsetTop - top) < 4 && other.querySelector(".field"));
    tickHolder.classList.toggle("beside-fields", beside);
  }
}
function alignSoon() {
  if (!aligning) aligning = requestAnimationFrame(alignTicks);
}
if (typeof window !== "undefined" && typeof MutationObserver !== "undefined" && typeof requestAnimationFrame === "function") {
  new MutationObserver(alignSoon).observe(document.documentElement, { childList: true, subtree: true });
  window.addEventListener("resize", alignSoon);
}

// A Back button for the top of a form or editor that took over a panel: it leaves the way
// Cancel does, without saving, so a long form need not be scrolled to its end to get out.
export function backBar(go, title = "Leave without saving", text = "‹ Back") {
  const bar  = element("div", "back-bar");
  const back = element("button", "button back-button", text);
  back.type  = "button";
  back.title = title;
  back.addEventListener("click", go);
  bar.append(back);
  return bar;
}
