// Phone mode: on a narrow screen a page's panels take turns, one at a time, with a tab for each
// (Templates | Launch, say). Choosing an item in a panel opens the panel after it, and a panel
// that appears (a host chosen on Inventory) comes to the front. On a wide screen nothing
// changes: the tabs are hidden and every panel shows.

// =============================================================================
// Imports
// =============================================================================

import { element } from "./dom.js";


// =============================================================================
// Constants
// =============================================================================

const NARROW    = "(max-width: 56.19em)";
// How long after a click the address is looked at, to see whether it chose an item.
const CHOSEN_MS = 250;
// The address the page was opened at, before its own code chose anything: a link to one item
// (a template, a project) opens with that item in front.
const ARRIVED_AT = typeof location === "undefined" ? "" : location.hash;


// =============================================================================
// Helpers
// =============================================================================

// The frame's own panels, in the order they are shown.
function panelsOf(frame) {
  return [...frame.children]
    .filter((child) => child.matches(".panel") && !child.hidden)
    .sort((a, b) => (Number(a.style.order) || 0) - (Number(b.style.order) || 0));
}

const nameOf = (panel) => panel.getAttribute("aria-label") ?? panel.querySelector("h1, h2")?.textContent?.trim() ?? "Panel";


// =============================================================================
// Core logic
// =============================================================================

// Start phone mode on a page whose frame holds two or more panels. Pages with their own way
// of switching (the run page's Overview | Log) are left alone.
export function startPhoneTabs() {
  if (typeof document === "undefined" || typeof matchMedia === "undefined") return null;
  const frame = document.querySelector(".frame");
  if (!frame || document.querySelector(".pane-switch") || panelsOf(frame).length < 2) return null;
  const tabs = element("div", "group phone-tabs");
  tabs.setAttribute("role", "tablist");
  tabs.setAttribute("aria-label", "Parts of this page");
  frame.append(tabs);
  document.body.classList.add("phone-tabbed");
  let current = null;

  function show(panel) {
    current = panel;
    draw();
    if (matchMedia(NARROW).matches) panel.scrollTop = 0;
  }

  function draw() {
    const panels = panelsOf(frame);
    if (!panels.includes(current)) current = panels[0];
    for (const panel of frame.querySelectorAll(":scope > .panel")) panel.toggleAttribute("data-phone-away", panel !== current);
    tabs.replaceChildren(...panels.map((panel) => {
      const tab = element("button", "", nameOf(panel));
      tab.type  = "button";
      tab.title = `Show ${nameOf(panel)}`;
      tab.setAttribute("role", "tab");
      tab.setAttribute("aria-selected", String(panel === current));
      tab.addEventListener("click", () => show(panel));
      return tab;
    }));
  }

  // The panel after the one in front: where a chosen item opens.
  function next() {
    const panels = panelsOf(frame);
    const at = panels.indexOf(current);
    if (at >= 0 && at + 1 < panels.length) show(panels[at + 1]);
  }

  // Only a person's own choice moves them on: a page choosing its first item as it opens
  // changes the address too, and must leave the list in front. Tabs inside a panel (the
  // Environments' kinds, say) change the address without choosing an item, so they stay put.
  // What changed after a click: the address (a page may set location.hash, or use
  // history.replaceState, which fires no event), or another panel's content (a button such as
  // New project opens its form there). Either way, that panel comes to the front.
  const touched = new Set();
  for (const panel of frame.querySelectorAll(":scope > .panel")) {
    new MutationObserver(() => touched.add(panel)).observe(panel, { childList: true, subtree: true });
  }
  frame.addEventListener("click", (event) => {
    if (!current?.contains(event.target) || event.target.closest?.(".tabs, [role=tablist], .phone-tabs")) return;
    const before = location.href;
    const link   = event.target.closest?.("a[href^='#']");
    // Choosing the item already chosen changes no address, but should still open it.
    if (link && link.getAttribute("href") === location.hash) {
      next();
      return;
    }
    const from = current;
    touched.clear();
    setTimeout(() => {
      if (current !== from) return;
      if (location.href !== before) {
        next();
        return;
      }
      // Only forward: saving a form redraws the list before it too, which must not take over.
      const panels = panelsOf(frame);
      const opened = event.target.closest?.("button")
        ? panels.slice(panels.indexOf(from) + 1).find((panel) => touched.has(panel)) : null;
      if (opened) show(opened);
    }, CHOSEN_MS);
  });
  // A table row chosen (the table engine says so): its item opens in the next panel.
  frame.addEventListener("item-chosen", (event) => { if (current?.contains(event.target)) next(); });
  // A panel shown or hidden, or the panels reordered: redraw the tabs, and bring a panel that
  // has just appeared to the front (unless it says it is only for reference beside the others:
  // data-phone-quiet, like the readme beside a template).
  for (const panel of frame.querySelectorAll(":scope > .panel")) {
    new MutationObserver((changes) => {
      if (changes.some((change) => change.attributeName === "hidden" && !panel.hidden) && !panel.hasAttribute("data-phone-quiet")) show(panel);
      else if (changes.some((change) => change.attributeName === "hidden") || tabs.childElementCount) draw();
    }).observe(panel, { attributes: true, attributeFilter: ["hidden", "style"] });
  }

  current = panelsOf(frame)[ARRIVED_AT.length > 1 ? 1 : 0] ?? panelsOf(frame)[0];
  draw();
  return { show, next };
}
