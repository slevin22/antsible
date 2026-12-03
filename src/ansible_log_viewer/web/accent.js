// Organization accents: the color that shows which organization a page belongs to. Each
// organization may set one in its org.yml; each person may choose another for themselves (kept
// in their preferences file, with any colors they added), or the color scheme's own. theme.js applies it before the page
// draws, from what this module last remembered; this module keeps that up to date and applies
// it again when the scheme or brightness changes.

// =============================================================================
// Imports
// =============================================================================

import { element } from "./dom.js";
import { send }    from "./session.js";


// =============================================================================
// Constants
// =============================================================================

const STORAGE = "antsible-accents";
const COLOR   = /^#[0-9a-f]{6}$/i;

// Ready-made colors, after Professional's accents; each is shown in every scheme, its
// lightness moved until it reads well there.
export const SWATCHES = [["#5b95ff", "Blue"], ["#8b93ff", "Indigo"], ["#b28cff", "Violet"],
                         ["#2fc4b2", "Teal"], ["#4cc27a", "Green"], ["#f2994a", "Orange"],
                         ["#f27aa0", "Rose"], ["#b4bcc8", "Graphite"]];

let mine    = {};
let added   = [];
let current = { org: "", accent: "", own: "" };
// Every accent row on the page (the color menu's, Profile's), redrawn together.
const rows = new Set();
const drawAll = () => { for (const redraw of rows) redraw(); };


// =============================================================================
// Helpers
// =============================================================================

function remember(org, accent) {
  try {
    const kept = JSON.parse(localStorage.getItem(STORAGE) ?? "{}");
    if (accent) kept[org] = accent;
    else delete kept[org];
    localStorage.setItem(STORAGE, JSON.stringify(kept));
  } catch {
    // Applied to this page all the same.
  }
}

// What a page shows: the person's choice, else the organization's.
export function effectiveAccent(chosen, own) {
  if (chosen === "scheme") return "";
  if (COLOR.test(chosen ?? "")) return chosen;
  return COLOR.test(own ?? "") ? own : "";
}

function apply() {
  window.antsibleAccent?.apply(current.accent);
}


// =============================================================================
// Core logic
// =============================================================================

// Work out and apply the accent for ``org`` (its listing from api/orgs).
export async function syncAccent(org) {
  if (!org) return;
  try {
    const response = await fetch("api/preferences");
    const found = response.ok ? await response.json() : {};
    mine  = found.accents ?? {};
    added = found.options?.own_accents ?? [];
  } catch {
    mine  = {};
    added = [];
  }
  current = { org: org.slug, own: org.accent ?? "", accent: effectiveAccent(mine[org.slug], org.accent) };
  remember(org.slug, current.accent);
  apply();
}

function swatch(label, value, pressed, color = "") {
  const button = element("button", "accent-choice");
  button.type  = "button";
  button.title = label;
  button.dataset.value = value;
  button.setAttribute("aria-label", label);
  button.setAttribute("aria-pressed", String(pressed));
  if (color) button.style.setProperty("--swatch", window.antsibleAccent?.brandFor(color) ?? color);
  return button;
}

// The accent row for the color menu, for the organization being worked in: its own accent
// (the default), the color scheme's own, ready-made colors, the person's added colors, and +
// to add one. ``schemeName()`` names the scheme now shown.
export function accentRow(org, schemeName, title = "Accent") {
  const part = element("div", "accents");
  const row  = element("div", "accent-row");
  row.setAttribute("role", "group");
  row.setAttribute("aria-label", `Accent for ${org.name}`);
  const label = element("p", "label", title);

  function draw() {
    const chosen = mine[org.slug] ?? "";
    const own = swatch(org.accent ? `${org.name}'s own (the default)` : `The default: ${org.name} has no accent, so the scheme's`,
                       "", !chosen, org.accent);
    own.classList.add("org-default");
    if (!org.accent) own.classList.add("scheme-own");
    const scheme = swatch(`${schemeName()}'s own accent`, "scheme", chosen === "scheme");
    scheme.classList.add("scheme-own");
    const ready = SWATCHES.map(([color, name]) => swatch(name, color, chosen === color, color));
    // Colors the person added, each with a × to remove it again.
    const extra = added.filter((color) => !SWATCHES.some(([ready]) => ready === color)).map((color) => {
      const holder = element("span", "accent-own");
      const remove = element("button", "accent-remove", "×");
      remove.type  = "button";
      remove.title = `Remove your color ${color}`;
      remove.setAttribute("aria-label", remove.title);
      remove.addEventListener("click", (event) => {
        event.stopPropagation();
        removeColor(color);
      });
      holder.append(swatch(`Your color ${color}`, color, chosen === color, color), remove);
      return holder;
    });
    const plus = element("label", "accent-choice accent-add");
    plus.title = "Add a color of your own";
    const picker = element("input", "accent-picker");
    picker.type  = "color";
    picker.value = COLOR.test(chosen) ? chosen : "#4f7cff";
    picker.setAttribute("aria-label", "Add a color of your own");
    plus.append(picker, element("span", "", "+"));
    picker.addEventListener("change", () => addColor(picker.value.toLowerCase()));
    // The scheme's own accent is drawn by the scheme's rules, not the organization's color.
    for (const node of [own, scheme].filter((item) => item.classList.contains("scheme-own"))) {
      node.dataset.scheme = document.documentElement.dataset.scheme || "indigo";
      node.dataset.theme  = document.documentElement.dataset.theme || "dark";
    }
    row.replaceChildren(own, scheme, ...ready, ...extra, plus);
    for (const button of row.querySelectorAll("button.accent-choice")) button.addEventListener("click", () => choose(button.dataset.value));
  }

  async function choose(value) {
    const result = await send("api/preferences/accent", { org: org.slug, accent: value });
    if (!result.ok) return;
    mine = result.body.accents ?? {};
    const shown = effectiveAccent(mine[org.slug], org.accent);
    remember(org.slug, shown);
    // Only the organization being worked in colors this page.
    if (org.slug === current.org) {
      current.accent = shown;
      apply();
    }
    drawAll();
  }

  async function addColor(color) {
    if (!SWATCHES.some(([ready]) => ready === color) && !added.includes(color)) {
      const kept = [...added, color].slice(-12);
      const result = await send("api/preferences/options", { options: { own_accents: kept } });
      if (result.ok) added = result.body.options.own_accents ?? kept;
    }
    await choose(color);
  }

  // Removing a color the organization is shown in goes back to the default.
  async function removeColor(color) {
    const result = await send("api/preferences/options", { options: { own_accents: added.filter((item) => item !== color) } });
    if (!result.ok) return;
    added = result.body.options.own_accents ?? [];
    if ((mine[org.slug] ?? "") === color) await choose("");
    else drawAll();
  }

  rows.add(draw);
  draw();
  part.append(label, row);
  // Swatches are drawn for the scheme and brightness now shown.
  new MutationObserver(draw).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme", "data-scheme"] });
  return part;
}

// The scheme and brightness change the surfaces an accent must read against.
new MutationObserver(apply).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme", "data-scheme"] });
