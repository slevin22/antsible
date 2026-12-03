// Organization accents: the color that shows which organization a page belongs to. Each
// organization may set one in its org.yml; each person may choose another for themselves (kept
// in their preferences file), or the color scheme's own. theme.js applies it before the page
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

let mine    = {};
let current = { org: "", accent: "", own: "" };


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
    mine = response.ok ? (await response.json()).accents ?? {} : {};
  } catch {
    mine = {};
  }
  current = { org: org.slug, own: org.accent ?? "", accent: effectiveAccent(mine[org.slug], org.accent) };
  remember(org.slug, current.accent);
  apply();
}

// Choices for the color menu: the organization's accent, the scheme's own, or one's own color.
export function accentMenu(org) {
  const part = element("div", "org-accent");
  const row  = element("div", "accent-row");
  row.setAttribute("role", "group");
  row.setAttribute("aria-label", `Accent for ${org.name}`);
  const chosen = mine[org.slug] ?? "";
  const option = (label, value, color) => {
    const button = element("button", "button small-button", label);
    button.type = "button";
    button.setAttribute("aria-pressed", String(chosen === value));
    if (color) {
      const swatch = element("span", "accent-dot");
      swatch.style.background = color;
      button.prepend(swatch);
    }
    button.addEventListener("click", () => choose(value));
    return button;
  };
  const picker = element("input", "accent-picker");
  picker.type = "color";
  picker.value = COLOR.test(chosen) ? chosen : COLOR.test(org.accent ?? "") ? org.accent : "#4f7cff";
  picker.setAttribute("aria-label", "Your own color for this organization");
  picker.title = "Your own color";
  picker.addEventListener("change", () => choose(picker.value));
  row.append(...(org.accent ? [option("The organization's", "", org.accent)] : []),
             option("The scheme's", org.accent ? "scheme" : ""), picker);
  part.append(element("p", "label", `${org.name}'s accent`), row);

  async function choose(value) {
    const result = await send("api/preferences/accent", { org: org.slug, accent: value });
    if (!result.ok) return;
    mine = result.body.accents ?? {};
    current.accent = effectiveAccent(mine[org.slug], org.accent);
    remember(org.slug, current.accent);
    apply();
    for (const button of row.querySelectorAll("button")) button.setAttribute("aria-pressed", "false");
    const pressed = [...row.querySelectorAll("button")].find((button) =>
      (button.textContent === "The organization's" && !mine[org.slug]) || (button.textContent === "The scheme's" && (mine[org.slug] === "scheme" || (!org.accent && !mine[org.slug]))));
    pressed?.setAttribute("aria-pressed", "true");
  }
  return part;
}

// The scheme and brightness change the surfaces an accent must read against.
new MutationObserver(apply).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme", "data-scheme", "data-accent"] });
