// Choosing from a long list by searching. ``pickMany``, several things: what is chosen shows as chips with
// a × each; typing narrows the list underneath, and a click or Enter adds one. Arrow keys move
// through the list, Escape closes it, and Backspace in an empty box takes off the last chip.

// =============================================================================
// Imports
// =============================================================================

import { matcher } from "./search.js";
import { element } from "./dom.js";


// =============================================================================
// Constants
// =============================================================================

const MAX_SHOWN = 50;
let lists = 0;


// =============================================================================
// Core logic
// =============================================================================

// ``options`` are the names that may be chosen; ``chosen`` those chosen now (one not among
// the options keeps its chip, marked with ``unknown``). ``change(list)`` follows each change.
// With ``free``, what is typed may be added too (an address, a group): Enter or a comma adds
// it, when ``free(text)`` says it is acceptable (true), or shows why not (a string). With
// ``resolve(text)``, a typed name stands for the value it returns (pat for local:pat), which
// is what is offered first and added. With ``single``, choosing replaces what was chosen.
export function pickMany({ options, chosen, change, placeholder = "Search…", label = "Search", unknown = "",
                           none = "Nothing to choose from.", free = null, labels = {}, resolve = null, single = false }) {
  // ``labels`` shows a value by its name (an inventory's folder name by its name, say).
  const labelOf = (value) => labels[value] ?? value;
  const picked = [...chosen];
  const root   = element("div", "pick-many");
  const chips  = element("div", "chips");
  const box    = element("input", "field");
  box.placeholder = placeholder;
  box.autocomplete = "off";
  box.spellcheck = false;
  const list   = element("ul", "pick-list");
  list.id      = `pick-list-${++lists}`;
  list.hidden  = true;
  list.setAttribute("role", "listbox");
  box.setAttribute("role", "combobox");
  box.setAttribute("aria-label", label);
  box.setAttribute("aria-controls", list.id);
  box.setAttribute("aria-expanded", "false");
  let found  = [];
  let active = 0;
  let note   = "";

  function show(open) {
    list.hidden = !open;
    box.setAttribute("aria-expanded", String(open));
  }

  function changed() {
    change([...picked]);
    drawChips();
    drawList();
  }

  function add(name) {
    if (single) picked.length = 0;
    if (!picked.includes(name)) picked.push(name);
    box.value = "";
    changed();
    box.focus();
  }

  function drawChips() {
    chips.replaceChildren(...picked.map((name) => {
      const known  = options.includes(name) || free;
      const chip   = element("span", `chip pick-chip${known ? "" : " unknown"}`, labelOf(name));
      chip.title   = !known && unknown ? unknown : labelOf(name);
      const remove = element("button", "pick-remove", "×");
      remove.type  = "button";
      remove.title = `Remove ${labelOf(name)}`;
      remove.setAttribute("aria-label", remove.title);
      remove.addEventListener("click", () => {
        picked.splice(picked.indexOf(name), 1);
        changed();
      });
      chip.append(remove);
      return chip;
    }));
  }

  function drawList() {
    const test = matcher(box.value);
    note = "";
    found  = options.filter((name) => !picked.includes(name) && test(`${name} ${labelOf(name)}`)).slice(0, MAX_SHOWN);
    // What is typed, as an entry of its own, first.
    const typed = resolve ? resolve(box.value.trim()) : box.value.trim();
    if (resolve && typed !== box.value.trim() && options.includes(typed) && !picked.includes(typed)) {
      found = [typed, ...found.filter((name) => name !== typed)];
    } else if (free && typed && !picked.includes(typed) && !found.includes(typed)) {
      const fits = free(typed);
      if (fits === true) found.unshift(typed);
      else if (typeof fits === "string") note = fits;
    }
    active = Math.min(active, Math.max(found.length - 1, 0));
    list.replaceChildren(...(found.length ? found.map((name, index) => {
      const fresh = free && !options.includes(name);
      const item = element("li", index === active ? "active" : "", fresh ? `Add “${name}”` : labelOf(name));
      item.id    = `${list.id}-${index}`;
      item.setAttribute("role", "option");
      item.setAttribute("aria-selected", String(index === active));
      // Pressed before the box loses focus, so the list is still there to take the click.
      item.addEventListener("mousedown", (event) => {
        event.preventDefault();
        add(name);
      });
      return item;
    }) : [element("li", "muted", note || (options.length ? "Nothing else matches." : none))]));
    if (found.length) box.setAttribute("aria-activedescendant", `${list.id}-${active}`);
    else box.removeAttribute("aria-activedescendant");
  }

  box.addEventListener("focus", () => { drawList(); show(true); });
  box.addEventListener("blur", () => {
    show(false);
    // A typed entry is kept when the box is left, as a comma would.
    const typed = resolve ? resolve(box.value.trim()) : box.value.trim();
    if (free && typed && !picked.includes(typed) && free(typed) === true) {
      if (single) picked.length = 0;
      picked.push(typed);
      box.value = "";
      changed();
    }
  });
  box.addEventListener("input", () => { active = 0; drawList(); show(true); });
  box.addEventListener("keydown", (event) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (!found.length) return;
      active = (active + (event.key === "ArrowDown" ? 1 : found.length - 1)) % found.length;
      drawList();
      show(true);
    } else if (event.key === "Enter" || (event.key === "," && free)) {
      if (event.key === "Enter" || box.value.trim()) event.preventDefault();
      if (found[active]) add(found[active]);
    } else if (event.key === "Escape" && !list.hidden) {
      // Closes the list only; the form's own Escape (leave the form) is for the next press.
      event.stopPropagation();
      show(false);
    } else if (event.key === "Backspace" && !box.value && picked.length) {
      picked.pop();
      changed();
    }
  });
  drawChips();
  const field = element("div", "pick-field");
  field.append(box, list);
  root.append(chips, field);
  return root;
}


// One thing from a long list, by searching: the box shows what is chosen; focusing it selects
// that text so typing starts a search; the list underneath narrows as it is typed, and a click
// or Enter chooses. Leaving the box without choosing puts back what was chosen. ``options`` are
// the values; ``labels`` shows a value by its name; ``change(value)`` follows a choice. With
// ``empty`` (a word such as "None"), choosing nothing is offered first.
export function pickOne({ options, value = "", change, labels = {}, placeholder = "Search…", label = "Search",
                          none = "Nothing to choose from.", empty = "" }) {
  const labelOf = (item) => (item === "" ? empty : labels[item] ?? item);
  let chosen = value;
  let found  = [];
  let active = 0;
  const root = element("div", "pick-one pick-field");
  const box  = element("input", "field");
  box.placeholder  = placeholder;
  box.autocomplete = "off";
  box.spellcheck   = false;
  box.value        = labelOf(chosen);
  const list = element("ul", "pick-list");
  list.id     = `pick-list-${++lists}`;
  list.hidden = true;
  list.setAttribute("role", "listbox");
  box.setAttribute("role", "combobox");
  box.setAttribute("aria-label", label);
  box.setAttribute("aria-controls", list.id);
  box.setAttribute("aria-expanded", "false");

  function show(open) {
    list.hidden = !open;
    box.setAttribute("aria-expanded", String(open));
  }

  function choose(item) {
    chosen    = item;
    box.value = labelOf(item);
    show(false);
    change(item);
  }

  // Everything while the box still shows the chosen thing; what matches once something is typed.
  function drawList(searching) {
    const test = matcher(searching ? box.value : "");
    found = [...(empty ? [""] : []), ...options].filter((item) => test(`${item} ${labelOf(item)}`)).slice(0, MAX_SHOWN);
    active = Math.min(active, Math.max(found.length - 1, 0));
    list.replaceChildren(...(found.length ? found.map((item, index) => {
      const row = element("li", index === active ? "active" : "", labelOf(item));
      row.id    = `${list.id}-${index}`;
      row.setAttribute("role", "option");
      row.setAttribute("aria-selected", String(item === chosen));
      // Pressed before the box loses focus, so the list is still there to take the click.
      row.addEventListener("mousedown", (event) => {
        event.preventDefault();
        choose(item);
      });
      return row;
    }) : [element("li", "muted", options.length ? "Nothing matches." : none)]));
    if (found.length) box.setAttribute("aria-activedescendant", `${list.id}-${active}`);
    else box.removeAttribute("aria-activedescendant");
  }

  box.addEventListener("focus", () => { box.select(); active = Math.max(0, found.indexOf(chosen)); drawList(false); show(true); });
  box.addEventListener("blur", () => { show(false); box.value = labelOf(chosen); });
  box.addEventListener("input", () => { active = 0; drawList(true); show(true); });
  box.addEventListener("keydown", (event) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (list.hidden) drawList(false);
      else if (found.length) active = (active + (event.key === "ArrowDown" ? 1 : found.length - 1)) % found.length;
      drawList(box.value !== labelOf(chosen));
      show(true);
    } else if (event.key === "Enter" && !list.hidden) {
      event.preventDefault();
      if (found[active] !== undefined) choose(found[active]);
    } else if (event.key === "Escape" && !list.hidden) {
      // Closes the list only; the form's own Escape (leave the form) is for the next press.
      event.stopPropagation();
      show(false);
      box.value = labelOf(chosen);
    }
  });
  root.append(box, list);
  // For a form that sets the choice itself (another field narrowed what may be chosen).
  root.set = (item) => { chosen = item; box.value = labelOf(item); };
  return root;
}
