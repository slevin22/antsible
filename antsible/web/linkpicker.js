// Choosing where a key's field comes from: a dialog listing the organization's other keys and
// each one's fields, searchable, so one secret can be shared. Resolves "key" (the same field
// name), "key.field", "" to unlink, or null when closed without choosing.

// =============================================================================
// Imports
// =============================================================================

import { element } from "./dom.js";


// =============================================================================
// Core logic
// =============================================================================

// ``field`` is the field being linked; ``keys`` the other keys, each with its type's fields
// (``fieldsOf(key)`` gives [{name, label}]); ``current`` the link it has now, if any.
export function pickLink(field, keys, fieldsOf, current = "") {
  return new Promise((resolve) => {
    const dialog = element("dialog", "confirm-dialog link-dialog");
    const head   = element("h2", "", `Where “${field}” comes from`);
    const about  = element("p", "small muted", "A linked field is always read from the other key, so changing that secret changes both.");
    const search = element("input", "field");
    search.type  = "search";
    search.placeholder = "Search keys and fields";
    search.setAttribute("aria-label", "Search keys and fields");
    const list   = element("div", "link-options");
    const unlink = element("button", "button", "Use its own value");
    unlink.type  = "button";
    unlink.hidden = !current;
    const cancel = element("button", "button", "Cancel");
    cancel.type  = "button";
    const actions = element("div", "form-actions");
    actions.append(unlink, cancel);
    dialog.append(head, about, search, list, actions);
    document.body.append(dialog);

    const answer = (value) => {
      dialog.close();
      dialog.remove();
      resolve(value);
    };

    function draw() {
      const wanted = search.value.trim().toLowerCase();
      const groups = keys.map((key) => {
        const fields = fieldsOf(key).filter((item) => !wanted
          || `${key.name} ${item.name} ${item.label}`.toLowerCase().includes(wanted));
        if (!fields.length) return null;
        const group = element("section", "link-group");
        group.append(element("h3", "small", key.name));
        const options = element("div", "chips");
        options.append(...fields.map((item) => {
          const target = item.name === field ? key.name : `${key.name}.${item.name}`;
          const choice = element("button", "chip", item.label || item.name);
          choice.type = "button";
          choice.title = target;
          choice.setAttribute("aria-pressed", String(current === target));
          if (item.name === field) choice.classList.add("link-same");
          choice.addEventListener("click", () => answer(target));
          return choice;
        }));
        group.append(options);
        return group;
      }).filter(Boolean);
      list.replaceChildren(...(groups.length ? groups : [element("p", "small muted", "No key has a field like that.")]));
    }

    search.addEventListener("input", draw);
    unlink.addEventListener("click", () => answer(""));
    cancel.addEventListener("click", () => answer(null));
    dialog.addEventListener("cancel", (event) => { event.preventDefault(); answer(null); });
    dialog.addEventListener("click", (event) => { if (event.target === dialog) answer(null); });
    draw();
    dialog.showModal();
    search.focus();
  });
}
