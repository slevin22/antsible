// The slim bar: the same navigation, in the same place, on every page.

// =============================================================================
// Imports
// =============================================================================

import { element }                  from "./dom.js";
import { applyFolding, toggleArea } from "./folding.js";
import { chosenOrganization, hasOrganizations, inOrganization, readOrganizations,
         switchOrganization }       from "./orgs.js";
import { readSession, signOut }     from "./session.js";
import { statusShape, svg }         from "./shapes.js";


// =============================================================================
// Constants
// =============================================================================

const ICONS = {
  run     : "M5 6h14M5 12h14M5 18h9",
  log     : "M7 3h7l4 4v14H7zM10 12h5M10 16h5",
  settings: "M4 7h10M18 7h2M4 17h2M10 17h10M16 5v4M8 15v4",
  guide   : "M6 4h12v16H6zM9 9h6M9 13h4",
  config  : "M7 4h10v16H7zM10 8h4M10 12h4M10 16h2",
  colors  : "M9 15a5 5 0 1 1 0-10 5 5 0 0 1 0 10M15 19a5 5 0 1 1 0-10 5 5 0 0 1 0 10",
  signOut : "M10 4H5v16h5M14 8l4 4-4 4M18 12H9",
  hide    : "M14 6l-6 6 6 6",
  signIn  : "M14 4h5v16h-5M10 8l4 4-4 4M14 12H4",
};

const PAGES = [["run", "Run", "./"], ["log", "Log", "log.html"], ["config", "Config", "config.html"],
               ["settings", "Settings", "settings.html"], ["guide", "Guide", "help.html"]];

// Contrast and saturation, then the brightness each scheme was designed around.
const SCHEMES = [
  ["",       "Indigo", "high, calm",        ""],
  ["canvas", "Canvas", "high, primaries",   "light"],
  ["carbon", "Carbon", "highest, one hue",  ""],
  ["hearth", "Hearth", "medium, earthy",    ""],
  ["cobalt", "Cobalt", "medium, vivid",     ""],
  ["fog",    "Fog",    "soft, muted",       ""],
  ["neon",   "Neon",   "high, maximum",     ""],
  ["moss",   "Moss",   "medium, one family", ""],
  ["rose",   "Rose",   "medium, pastel",    "light"],
  ["arctic", "Arctic", "high, crisp",       "light"],
  ["clay",   "Clay",   "soft, warm",        ""],
  ["grape",  "Grape",  "medium, rich",      ""],
  ["signal", "Signal", "extreme, plain",    ""],
];

// After published terminal themes.
const TERMINAL_SCHEMES = [
  ["dracula",    "Dracula",     "high, vivid",   ""],
  ["catppuccin", "Catppuccin",  "soft, pastel",  ""],
  ["nord",       "Nord",        "soft, cool",    ""],
  ["gruvbox",    "Gruvbox",     "medium, warm",  ""],
  ["tokyo",      "Tokyo Night", "medium, cool",  ""],
  ["everforest", "Everforest",  "soft, natural", ""],
  ["kanagawa",   "Kanagawa",    "medium, muted", ""],
  ["solarized",  "Solarized",   "soft, precise", ""],
];
const SAMPLES = ["brand", "running", "ok", "changed", "failed"];
const STORAGE = "antsible-colors";


// =============================================================================
// Colors
// =============================================================================

function remember() {
  const { theme, scheme } = document.documentElement.dataset;
  try {
    localStorage.setItem(STORAGE, JSON.stringify({ theme, scheme }));
  } catch {
    // The choice still applies to this page; it just will not be remembered.
  }
}

function choose(menu, colors) {
  for (const [name, value] of Object.entries(colors)) {
    if (value) document.documentElement.dataset[name] = value;
    else       delete document.documentElement.dataset[name];
  }
  remember();
  for (const button of menu.querySelectorAll("[data-kind]")) {
    const { kind, value } = button.dataset;
    button.setAttribute("aria-pressed", String((document.documentElement.dataset[kind] ?? "") === value));
  }
}

function choice(menu, kind, text, value, colors, className = "") {
  const button = element("button", className);
  button.dataset.kind  = kind;
  button.dataset.value = value;
  button.append(element("span", "", text));
  button.addEventListener("click", () => choose(menu, colors));
  return button;
}

// A scheme's button wears that scheme, so it is a sample of itself.
function schemeChoice(menu, [value, text, note, theme]) {
  const button = choice(menu, "scheme", text, value, { scheme: value, theme }, "scheme");
  button.dataset.scheme = value || "indigo";
  button.dataset.theme  = theme || "dark";
  button.firstElementChild.append(element("span", "note", note));
  button.append(...SAMPLES.map((status) => {
    const shape = statusShape(status === "brand" ? "running" : status);
    if (status === "brand") shape.setAttribute("class", "shape solid brand");
    return shape;
  }));
  return button;
}

function colorMenu() {
  const menu   = element("div", "color-menu");
  const themes = element("div", "group");
  themes.append(choice(menu, "theme", "Dark",  "",      { theme: "" }),
                choice(menu, "theme", "Light", "light", { theme: "light" }));
  themes.setAttribute("role", "group");
  themes.setAttribute("aria-label", "Brightness");

  const list = (schemes) => {
    const node = element("div");
    node.append(...schemes.map((scheme) => schemeChoice(menu, scheme)));
    return node;
  };
  menu.append(element("p", "label", "Brightness"), themes,
              element("p", "label", "Colors"), list(SCHEMES),
              element("p", "label", "After terminal themes"), list(TERMINAL_SCHEMES));
  menu.hidden = true;
  choose(menu, {});
  return menu;
}


// =============================================================================
// Bar
// =============================================================================

function entry(tag, icon, text) {
  const node = element(tag);
  node.append(svg("svg", { viewBox: "0 0 24 24", "aria-hidden": "true" }, svg("path", { d: ICONS[icon] })),
              element("span", "", text));
  return node;
}

function pageLink([id, text, address], current) {
  const link = entry("a", id, text);
  link.id    = `nav-${id}`;
  link.href  = address;
  if (id === current) link.setAttribute("aria-current", "page");
  return link;
}

// A bar button that opens a menu beside the bar; Escape or a click elsewhere closes it.
function opensMenu(button, menu) {
  const show = (open) => {
    menu.hidden = !open;
    button.setAttribute("aria-expanded", String(open));
  };
  show(false);
  button.addEventListener("click", () => show(menu.hidden));
  document.addEventListener("keydown", (event) => { if (event.key === "Escape") show(false); });
  document.addEventListener("click", (event) => {
    if (!menu.contains(event.target) && !button.contains(event.target)) show(false);
  });
  return button;
}

function colorButton(menu) {
  return opensMenu(entry("button", "colors", "Colors"), menu);
}


// =============================================================================
// Organizations
// =============================================================================

function initials(name) {
  const words = name.split(/[\s_-]+/).filter(Boolean);
  return (words.length > 1 ? words[0][0] + words[1][0] : name.slice(0, 2)).toUpperCase();
}

function organizationMenu(organizations, chosen) {
  const menu = element("div", "org-menu");
  menu.append(element("p", "label", "Organization"));
  for (const { slug, name, broken } of organizations) {
    const button = element("button", "org-choice");
    const label  = element("span", "grow", name);
    if (broken) label.append(element("span", "note-inline", "Has problems, not loaded"));
    button.append(element("span", "org-badge", initials(name)), label);
    button.setAttribute("aria-pressed", String(slug === chosen));
    button.addEventListener("click", () => switchOrganization(slug));
    menu.append(button);
  }
  return menu;
}

// The organization being worked in, at the top of the bar. Shown only once organizations are
// configured; the page links carry it so that every page opens in the same one.
async function organizationEntry(bar) {
  const { organizations } = await readOrganizations();
  const chosen = chosenOrganization(organizations);
  for (const [id, , address] of PAGES) {
    document.getElementById(`nav-${id}`).href = inOrganization(address, chosen);
  }
  if (!hasOrganizations(organizations)) return;

  const current = organizations.find((organization) => organization.slug === chosen);
  const button  = element("button", "org-entry");
  button.title  = `Organization: ${current.name}`;
  button.append(element("span", "org-badge", initials(current.name)),
                element("span", "org-name", current.name));
  const menu = organizationMenu(organizations, chosen);
  menu.hidden = true;
  document.body.append(menu);
  bar.prepend(opensMenu(button, menu));
}

// The bar shrinks to a strip that brings it back.
function hideButton(bar) {
  const button = entry("button", "hide", "Hide");
  button.classList.add("hide-bar");
  button.dataset.foldArea = "bar";
  button.dataset.foldName = "the page bar";
  button.addEventListener("click", (event) => {
    event.stopPropagation();
    toggleArea("bar");
  });
  return button;
}

async function accountEntry(bar) {
  const { user, required, methods, oidc } = await readSession();
  if (user) {
    const button = entry("button", "signOut", "Sign out");
    button.title = `Signed in as ${user}`;
    button.addEventListener("click", signOut);
    bar.insertBefore(button, bar.querySelector(".hide-bar"));
  } else if (required || methods.length || oidc) {
    const link = entry("a", "signIn", "Sign in");
    link.href  = "login.html";
    bar.insertBefore(link, bar.querySelector(".hide-bar"));
  }
}

export function drawNavbar(current) {
  const bar    = document.getElementById("slim-bar");
  const menu   = colorMenu();
  const spring = element("span", "spring");
  spring.setAttribute("aria-hidden", "true");
  bar.append(...PAGES.map((page) => pageLink(page, current)), spring, colorButton(menu), hideButton(bar));
  document.body.append(menu);
  applyFolding();
  accountEntry(bar).catch(() => {});
  organizationEntry(bar).catch(() => {});
}

// Keep the Run and Log links on the run being looked at, in the same organization.
export function linkRun(runId) {
  const hash = `#${encodeURIComponent(runId)}`;
  document.getElementById("nav-run").href = `./${location.search}${hash}`;
  document.getElementById("nav-log").href = `log.html${location.search}${hash}`;
}
