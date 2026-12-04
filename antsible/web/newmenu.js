// A New… button that opens a small menu of the kinds of thing a page can make. The menu holds
// the page's own buttons, so each keeps its own handler; choosing one closes the menu.
//
// The menu is a popover, in the page's top layer, so the side panel it opens from (a scrolling
// box) cannot clip it; the browser closes it on Escape or a click elsewhere.

// =============================================================================
// Constants
// =============================================================================

// How close to the window's edge a menu may come.
const EDGE = 8;


// =============================================================================
// Helpers
// =============================================================================

// Put a popover menu under its button, kept inside the window: left edges lined up (``side``
// "left", for a button near the left of the page) or right edges (``side`` "right").
export function placeUnder(menu, anchor, side = "right") {
  const box   = anchor.getBoundingClientRect();
  const width = menu.offsetWidth;
  const left  = side === "left" ? box.left : box.right - width;
  menu.style.top  = `${Math.min(box.bottom + 4, window.innerHeight - menu.offsetHeight - EDGE)}px`;
  menu.style.left = `${Math.max(EDGE, Math.min(left, window.innerWidth - width - EDGE))}px`;
}


// =============================================================================
// Core logic
// =============================================================================

// ``opener`` opens ``menu``; the menu's buttons are its items. The opener hides itself when
// every item is hidden (nothing this person may make).
export function wireNewMenu(opener, menu) {
  const items = () => [...menu.querySelectorAll("button")].filter((item) => !item.hidden);
  menu.popover = "auto";
  menu.hidden  = false;
  opener.popoverTargetElement = menu;
  opener.setAttribute("aria-haspopup", "menu");
  menu.setAttribute("role", "menu");
  for (const item of menu.querySelectorAll("button")) item.setAttribute("role", "menuitem");
  menu.addEventListener("toggle", (event) => {
    const open = event.newState === "open";
    if (open) {
      placeUnder(menu, opener, "left");
      items()[0]?.focus();
    }
  });
  menu.addEventListener("click", (event) => {
    if (event.target.closest("button")) menu.hidePopover();
  });
  menu.addEventListener("keydown", (event) => {
    const list = items();
    const at   = list.indexOf(document.activeElement);
    if (event.key === "ArrowDown") list[(at + 1) % list.length]?.focus();
    else if (event.key === "ArrowUp") list[(at - 1 + list.length) % list.length]?.focus();
    else return;
    event.preventDefault();
  });
  // Shown only when it has something to offer, as the items' own rules decide.
  const update = () => { opener.hidden = items().length === 0; };
  new MutationObserver(update).observe(menu, { subtree: true, attributes: true, attributeFilter: ["hidden"] });
  update();
}
