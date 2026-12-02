// The slim bar: the same navigation, in the same place, on every page.

// =============================================================================
// Imports
// =============================================================================

import { element }              from "./dom.js";
import { applyFolding, toggleArea } from "./folding.js";
import { readSession, signOut } from "./session.js";
import { statusShape, svg }     from "./shapes.js";


// =============================================================================
// Constants
// =============================================================================

const ICONS = {
  run     : "M5 6h14M5 12h14M5 18h9",
  log     : "M7 3h7l4 4v14H7zM10 12h5M10 16h5",
  settings: "M4 7h10M18 7h2M4 17h2M10 17h10M16 5v4M8 15v4",
  guide   : "M6 4h12v16H6zM9 9h6M9 13h4",
  colors  : "M9 15a5 5 0 1 1 0-10 5 5 0 0 1 0 10M15 19a5 5 0 1 1 0-10 5 5 0 0 1 0 10",
  signOut : "M10 4H5v16h5M14 8l4 4-4 4M18 12H9",
  hide    : "M14 6l-6 6 6 6",
  signIn  : "M14 4h5v16h-5M10 8l4 4-4 4M14 12H4",
};

const PAGES = [["run", "Run", "./"], ["log", "Log", "log.html"],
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

function colorButton(menu) {
  const button = entry("button", "colors", "Colors");
  const show   = (open) => {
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
}

// Keep the Run and Log links on the run being looked at.
export function linkRun(runId) {
  const hash = `#${encodeURIComponent(runId)}`;
  document.getElementById("nav-run").href = `./${hash}`;
  document.getElementById("nav-log").href = `log.html${hash}`;
}
