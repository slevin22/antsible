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
// ``type`` (email, search…). Spaces at either end are taken off when the box is left (dom.js,
// for every text box); ``trim: false`` keeps them, for an answer where they may be meant.
export function input(value, placeholder = "", { label = "", list = "", type = "", trim = true } = {}) {
  const box = element("input", "field");
  if (type) box.type = type;
  box.value = value ?? "";
  box.placeholder = placeholder;
  box.spellcheck = false;
  if (label) box.setAttribute("aria-label", label);
  if (list) box.setAttribute("list", list);
  if (!trim) box.dataset.keepSpaces = "";
  return box;
}

// Suggestions for a text box (a datalist named ``id``), typed text still allowed. Returns the
// list, to place beside the box.
export function suggest(box, values, id) {
  const list = element("datalist");
  list.id = id;
  list.append(...values.map((value) => Object.assign(element("option"), { value })));
  box.setAttribute("list", id);
  return list;
}

// A box for a new folder or file name. Capitals and spaces are turned, as they are typed, into
// lowercase and underscores (the names Antsible accepts), and the help line says why. Wrap the
// box before adding other listeners, so theirs see the changed name.
export const FOLDER_NAME_NOTE = "Made lowercase, spaces as _: names have no capitals or spaces";

// The name Antsible would accept for what was typed: lowercase, with _ for spaces.
export const folderNameFor = (text) => text.toLowerCase().replace(/\s/g, "_");

export function folderName(box) {
  box.autocapitalize = "none";
  box.classList.add("folder-name-box");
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

// A field a form refused: marked invalid until it is typed in, scrolled to and focused, so the
// message under the form leads to it.
const FOLDER_PATTERN = /^[a-z0-9][a-z0-9_-]{0,62}$/;

export function pointAt(field) {
  if (!field) return;
  field.setAttribute("aria-invalid", "true");
  field.classList.add("field-problem");
  field.addEventListener("input", () => {
    field.removeAttribute("aria-invalid");
    field.classList.remove("field-problem");
  }, { once: true });
  field.scrollIntoView({ block: "nearest" });
  field.focus({ preventScroll: true });
}

// Point at the first field in ``root`` that is required and empty, or a folder name that is not
// one Antsible accepts.
export function pointAtMissing(root) {
  const fields = [...root.querySelectorAll("input, select, textarea")]
    .filter((field) => !field.disabled && field.getClientRects().length);
  pointAt(fields.find((field) => (field.getAttribute("aria-required") === "true" && !field.value.trim())
    || (field.classList.contains("folder-name-box") && field.value && !FOLDER_PATTERN.test(field.value))));
}

// The folder name Antsible would make from an item's name: lowercase, _ for spaces, only
// letters, digits, dashes and underscores, starting with a letter or digit, at most 63 long.
export const folderNameFrom = (text) => text.toLowerCase().normalize("NFKD")
  .replace(/[\u0300-\u036f]/g, "").trim().replace(/\s+/g, "_").replace(/[^a-z0-9_-]/g, "")
  .replace(/^[^a-z0-9]+/, "").slice(0, 63);

// A new item's folder name follows its name as the name is typed, until someone types in the
// folder box (emptying it hands it back to the name). A box that already holds a name, or is
// disabled, is left alone. The box hears an input event, so the form's own listeners see it.
export function folderFollows(nameBox, folderBox) {
  let own = Boolean(folderBox.value);
  folderBox.addEventListener("input", (event) => {
    if (event.isTrusted) own = Boolean(folderBox.value);
  });
  nameBox.addEventListener("input", () => {
    if (own || folderBox.disabled) return;
    folderBox.value = folderNameFrom(nameBox.value);
    folderBox.dispatchEvent(new Event("input"));
  });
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

// Two or three choices, all in view: radio buttons in a row. ``options`` are [value, text]
// pairs (a third item is a line of help under the text); ``change(value)`` follows a choice.
// Use ``choice`` (a list that opens) for four or more.
let radioGroups = 0;
export function radios(options, value, change, label = "") {
  const group = element("div", "radios");
  group.setAttribute("role", "radiogroup");
  if (label) group.setAttribute("aria-label", label);
  const name = `radios-${++radioGroups}`;
  for (const [key, text, help = ""] of options) {
    const box = element("input");
    box.type    = "radio";
    box.name    = name;
    box.value   = key;
    box.checked = key === value;
    box.addEventListener("change", () => { if (box.checked) change(key); });
    const item = element("label", "radio");
    item.append(box, element("span", "", text));
    if (help) item.title = help;
    group.append(item);
  }
  return group;
}

// The number a box holds, or why it will not do: empty is ``empty`` (the default, undefined),
// anything else must be a whole number within ``min`` and ``max``.
export function numberIn(text, { min = 0, max = Infinity, empty = undefined } = {}) {
  const typed = String(text ?? "").trim();
  if (!typed) return { value: empty, problem: "" };
  if (!/^-?\d+$/.test(typed)) return { value: empty, problem: "A whole number" };
  const value = Number.parseInt(typed, 10);
  if (value < min) return { value: empty, problem: `At least ${min}` };
  if (value > max) return { value: empty, problem: `At most ${max}` };
  return { value, problem: "" };
}

// A box for an amount, with its unit beside it: only numbers go in, the limits are the
// browser's to enforce as well, and what is wrong is said at the field, never silently put
// right. ``change(value)`` is told the number, or ``empty`` when the box is empty or wrong.
// The element returned goes where a text box would (in ``labelled``); its ``input`` is the box.
export function numberField(value, { min = 0, max = undefined, unit = "", placeholder = "", empty = undefined,
                                     label = "", change = () => {} } = {}) {
  const box = element("input", "field");
  box.type        = "number";
  box.inputMode   = "numeric";
  box.min         = String(min);
  if (max !== undefined) box.max = String(max);
  box.step        = "1";
  box.value       = value ?? "";
  box.placeholder = placeholder;
  if (label) box.setAttribute("aria-label", label);
  const note = element("span", "field-problem small failed");
  note.hidden = true;
  box.addEventListener("input", () => {
    // A number box holding letters reports "" with badInput set; that is wrong, not empty.
    const found = box.validity.badInput ? { value: empty, problem: "A whole number" }
      : numberIn(box.value, { min, max: max ?? Infinity, empty });
    note.hidden = !found.problem;
    note.textContent = found.problem;
    box.setAttribute("aria-invalid", String(Boolean(found.problem)));
    change(found.value);
  });
  const holder = element("span", "number-field");
  holder.append(box, ...(unit ? [element("span", "unit small muted", unit)] : []), note);
  holder.input = box;
  return holder;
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
