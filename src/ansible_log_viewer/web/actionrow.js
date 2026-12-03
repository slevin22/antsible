// A row with actions: a mark, what the row is about, and its buttons at the right, always the
// same size and place. When the row is too narrow for the buttons they fold into a ⋯ menu.

// =============================================================================
// Imports
// =============================================================================

import { element } from "./dom.js";


// =============================================================================
// Core logic
// =============================================================================

// A plain button for a row, with its tooltip.
export function rowButton(text, title = "", className = "button") {
  const button = element("button", className, text);
  button.type  = "button";
  if (title) button.title = title;
  return button;
}

// ``body`` is a node or a list of nodes; ``actions`` the row's buttons, most used first.
export function actionRow({ mark = null, body, actions = [], className = "", label = "" }) {
  const row  = element("div", `action-row${className ? ` ${className}` : ""}`);
  const main = element("div", "action-body");
  main.append(...(Array.isArray(body) ? body : [body]));
  if (mark) row.append(mark);
  row.append(main);
  if (!actions.length) return row;
  row.classList.add("with-actions");
  const holder = element("div", "row-actions");
  holder.append(...actions);
  const more = element("button", "button row-more", "⋯");
  more.type  = "button";
  more.title = label ? `Actions for ${label}` : "Actions";
  more.setAttribute("aria-label", more.title);
  more.setAttribute("aria-expanded", "false");
  const show = (open) => {
    row.classList.toggle("open", open);
    more.setAttribute("aria-expanded", String(open));
  };
  more.addEventListener("click", (event) => {
    event.stopPropagation();
    show(!row.classList.contains("open"));
  });
  holder.addEventListener("click", () => show(false));
  document.addEventListener("click", (event) => { if (!row.contains(event.target)) show(false); });
  document.addEventListener("keydown", (event) => { if (event.key === "Escape") show(false); });
  row.append(more, holder);
  return row;
}
