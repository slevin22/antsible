// A New… button that opens a small menu of the kinds of thing a page can make. The menu holds
// the page's own buttons, so each keeps its own handler; choosing one closes the menu.

// =============================================================================
// Core logic
// =============================================================================

// ``opener`` opens ``menu``; the menu's buttons are its items. The opener hides itself when
// every item is hidden (nothing this person may make).
export function wireNewMenu(opener, menu) {
  const items = () => [...menu.querySelectorAll("button")].filter((item) => !item.hidden);
  const show = (open) => {
    menu.hidden = !open;
    opener.setAttribute("aria-expanded", String(open));
    if (open) items()[0]?.focus();
  };
  opener.setAttribute("aria-haspopup", "menu");
  opener.setAttribute("aria-expanded", "false");
  menu.setAttribute("role", "menu");
  for (const item of menu.querySelectorAll("button")) item.setAttribute("role", "menuitem");
  opener.addEventListener("click", (event) => {
    event.stopPropagation();
    show(menu.hidden);
  });
  menu.addEventListener("click", (event) => {
    if (event.target.closest("button")) show(false);
  });
  menu.addEventListener("keydown", (event) => {
    const list = items();
    const at   = list.indexOf(document.activeElement);
    if (event.key === "ArrowDown") list[(at + 1) % list.length]?.focus();
    else if (event.key === "ArrowUp") list[(at - 1 + list.length) % list.length]?.focus();
    else return;
    event.preventDefault();
  });
  document.addEventListener("click", (event) => {
    if (!menu.contains(event.target) && event.target !== opener) show(false);
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !menu.hidden) {
      show(false);
      opener.focus();
    }
  });
  // Shown only when it has something to offer, as the items' own rules decide.
  const update = () => { opener.hidden = items().length === 0; };
  new MutationObserver(update).observe(menu, { subtree: true, attributes: true, attributeFilter: ["hidden"] });
  update();
}
