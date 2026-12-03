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
export function labelled(text, control, help = "") {
  const label = element("label", "form-field");
  label.append(element("span", "name", text), control, element("span", "help", help));
  return label;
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
