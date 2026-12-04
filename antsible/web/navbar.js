// The slim bar: the same navigation, in the same place, on every page.

// =============================================================================
// Imports
// =============================================================================

import { accentRow, syncAccent }    from "./accent.js";
import { closeOnOutside, colorBrandName, element } from "./dom.js";
import { applyFolding, toggleArea } from "./folding.js";
import { chosenOrganization, hasOrganizations, inOrganization, readOrganizations,
         switchOrganization }       from "./orgs.js";
import { installKeys }              from "./palette.js";
import { readSession, send, signOut } from "./session.js";
import { statusShape, svg }         from "./shapes.js";
import { startTooltips }            from "./tooltips.js";


// =============================================================================
// Constants
// =============================================================================

const ICONS = {
  home     : "M4 11l8-7 8 7v9H4zM10 20v-5h4v5",
  runs     : "M5 6h14M5 12h14M5 18h9",
  launch   : "M8 5l11 7-11 7z",
  approvals: "M5 12.5l4 4L19 7",
  projects : "M3 6h7l2 2h9v11H3z",
  inventory: "M4 5h16v5H4zM4 14h16v5H4zM7.5 7.5h.01M7.5 16.5h.01",
  environments: "M4 4h4v16H4zM10 4h4v16h-4zM15.5 5.4l3.4-.9 3.6 14.6-3.4.9z",
  artifacts: "M4 8l8-4 8 4v8l-8 4-8-4zM4 8l8 4 8-4M12 12v8",
  credentials: "M8 20a4 4 0 1 1 3.6-5.7L19 7M16 10l2 2M18.5 7.5l1.5 1.5",
  schedules: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3 3",
  organizations: "M3 21h18M5 21V8l7-5 7 5v13M9 21v-5h6v5M9 11h.01M15 11h.01",
  people   : "M9 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM3 20a6 6 0 0 1 12 0M16 5.3a3 3 0 0 1 0 5.4M18 14.5a6 6 0 0 1 3 5.5",
  alerts   : "M6 16v-5a6 6 0 0 1 12 0v5l2 2H4zM10 21h4",
  runners  : "M7 7h10v10H7zM10 3v4M14 3v4M10 17v4M14 17v4M3 10h4M3 14h4M17 10h4M17 14h4",
  activity : "M3 12h4l3-8 4 16 3-8h4",
  settings: "M4 7h10M18 7h2M4 17h2M10 17h10M16 5v4M8 15v4",
  guide   : "M6 4h12v16H6zM9 9h6M9 13h4",
  config  : "M7 4h10v16H7zM10 8h4M10 12h4M10 16h2",
  colors  : "M9 15a5 5 0 1 1 0-10 5 5 0 0 1 0 10M15 19a5 5 0 1 1 0-10 5 5 0 0 1 0 10",
  signOut : "M10 4H5v16h5M14 8l4 4-4 4M18 12H9",
  profile : "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21a8 8 0 0 1 16 0",
  server  : "M4 4h16v6H4zM4 14h16v6H4zM8 7h.01M8 17h.01",
  hide    : "M14 6l-6 6 6 6",
  resources: "M3 7l9-4 9 4-9 4zM3 12l9 4 9-4M3 17l9 4 9-4",
  admin   : "M12 3l8 3v6c0 4.5-3.4 8-8 9-4.6-1-8-4.5-8-9V6zM9 12l2 2 4-4",
  oversight: "M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z",
  more    : "M6 9l6 6 6-6",
  signIn  : "M14 4h5v16h-5M10 8l4 4-4 4M14 12H4",
};

// The bar's groups, in plan order: work, things, and looking after the place. An entry with no
// address is not built yet; it is shown dimmed, with when it arrives.
const GROUPS = [
  [["home", "Home", "./"], ["runs", "Runs", "runs.html"], ["launch", "Launch", "launch.html"]],
  [["inventory", "Inventory", "inventory.html"]],
  [["runners", "Runners", null, "a later milestone"]],
];
// Who may act, when runs start on their own, who signs off, and what to hear and look back on:
// folded into one entry.
const OVERSIGHT = [["people", "People", "people.html"], ["schedules", "Schedules", "schedules.html"],
                   ["approvals", "Approvals", "approvals.html"],
                   ["alerts", "Alerts", null, "a later milestone"],
                   ["activity", "Activity", null, "a later milestone"]];
// Looking after the place, for server administrators (Configurations also for organization
// administrators), and one's own settings. Short labels fit the bar; tooltips give the names.
const ADMIN    = [["organizations", "Orgs", "organizations.html", "", "Organizations"],
                  ["server", "Server", "settings.html", "", "Server settings"],
                  ["config", "Configs", "config.html", "", "Configurations"]];
const PROFILE  = ["profile", "Profile", "profile.html", "", "Your profile: who you are, your accents, editor and password"];
const GUIDE = ["guide", "Guide", "guide.html"];
// What runs are made from, folded into one entry like Admin and Settings.
const RESOURCES = [["projects", "Projects", "projects.html"], ["environments", "Envs", "environments.html", "", "Environments, and the library they are built from"],
                   ["artifacts", "Artifacts", "artifacts.html"], ["credentials", "Creds", "credentials.html", "", "Credentials"]];
const PAGES = [...GROUPS.flat(), ...RESOURCES, ...OVERSIGHT, ...ADMIN, PROFILE, GUIDE].filter(([, , address]) => address);

// Contrast and saturation, then the brightness each scheme was designed around.
// Professional is the default (no scheme set); the others differ in contrast or character.
// Hue is the accent color's to change, in any scheme.
const SCHEMES = [
  ["",       "Professional", "high, restrained", "light"],
  ["canvas", "Canvas",       "high, primaries",  "light"],
  ["carbon", "Carbon",       "highest, one hue", "dark"],
  ["fog",    "Fog",          "soft, muted",      "dark"],
  ["neon",   "Neon",         "high, maximum",    "dark"],
  ["signal", "Signal",       "extreme, plain",   "dark"],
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

// The name of the color scheme now shown.
function schemeName() {
  const value = document.documentElement.dataset.scheme ?? "";
  return [...SCHEMES, ...TERMINAL_SCHEMES].find(([slug]) => slug === value)?.[1] ?? "Professional";
}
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
  const button = choice(menu, "scheme", text, value, { scheme: value, theme: theme || "dark" }, "scheme");
  button.dataset.scheme = value || "pro";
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
  themes.append(choice(menu, "theme", "Light", "light", { theme: "light" }),
                choice(menu, "theme", "Dark",  "dark",  { theme: "dark" }));
  themes.setAttribute("role", "group");
  themes.setAttribute("aria-label", "Brightness");

  const list = (schemes) => {
    const node = element("div");
    node.append(...schemes.map((scheme) => schemeChoice(menu, scheme)));
    return node;
  };
  menu.append(element("p", "label", "Page bar"), layoutChooser(),
              element("p", "label", "Brightness"), themes,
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
  const node = element(tag, "bar-entry");
  node.title = text;
  node.append(svg("svg", { viewBox: "0 0 24 24", "aria-hidden": "true" }, svg("path", { d: ICONS[icon] })),
              element("span", "", text));
  return node;
}

function pageLink([id, text, address, arrives, title], current) {
  if (!address) {
    const later = entry("span", id, text);
    later.classList.add("later");
    later.setAttribute("aria-disabled", "true");
    later.title = `${text} arrives with ${arrives}.`;
    return later;
  }
  const link = entry("a", id, text);
  link.id    = `nav-${id}`;
  link.href  = address;
  if (title) link.title = title;
  if (id === current) link.setAttribute("aria-current", "page");
  return link;
}

const FOLDS = "antsible-bar-groups";

function openGroups() {
  try {
    return JSON.parse(localStorage.getItem(FOLDS) ?? "{}") ?? {};
  } catch {
    return {};
  }
}

// The named groups on the bar, so that opening one folds the others: only one is open at a time.
const namedGroups = [];

// The bar's layouts: slim (icons with short labels, the default), a side bar with room for its
// labels, or across the top with each group a menu. Kept in the person's preferences, and in
// this browser so a page opens with it at once.
const NAV_STORAGE = "antsible-nav";
const NAV_LAYOUTS = [["", "Slim", "Icons with short labels down the side"],
                     ["side", "Side bar", "A wider bar down the side, with room for its labels"],
                     ["top", "Top bar", "Across the top of the page; each group opens as a menu"]];
const navLayout = () => document.documentElement.dataset.nav ?? "";
const choosers = new Set();

function showLayout(layout) {
  if (layout) document.documentElement.dataset.nav = layout;
  else delete document.documentElement.dataset.nav;
  try {
    if (layout) localStorage.setItem(NAV_STORAGE, layout);
    else localStorage.removeItem(NAV_STORAGE);
  } catch {
    // This page still shows it.
  }
  for (const chooser of choosers) {
    for (const button of chooser.querySelectorAll("button")) {
      button.setAttribute("aria-pressed", String(button.dataset.layout === layout));
    }
  }
  // Across the top, groups are menus: all closed. Down the side, the page's own group opens.
  const first = layout === "top" ? null : namedGroups.find((group) => group.here)
    ?? namedGroups.find((group) => group.left);
  for (const group of namedGroups) group.show(group === first);
}

// Slim | Side bar | Top bar: for the Colors menu and Profile. A choice is saved for the person.
export function layoutChooser() {
  const chooser = element("div", "group toggles");
  chooser.setAttribute("role", "group");
  chooser.setAttribute("aria-label", "Page bar");
  chooser.append(...NAV_LAYOUTS.map(([layout, text, title]) => {
    const button = element("button", "", text);
    button.type  = "button";
    button.title = title;
    button.dataset.layout = layout;
    button.setAttribute("aria-pressed", String(layout === navLayout()));
    button.addEventListener("click", () => {
      showLayout(layout);
      send("api/preferences/options", { options: { nav: layout || null } }).catch(() => {});
    });
    return button;
  }));
  choosers.add(chooser);
  return chooser;
}

// The layout kept in the person's preferences wins over this browser's, once it is read.
async function readLayout() {
  try {
    const reply = await fetch("api/preferences");
    if (!reply.ok) return;
    const nav = (await reply.json()).options?.nav ?? "";
    if (nav !== navLayout()) showLayout(nav);
  } catch {
    // This browser's choice stands.
  }
}

function rememberOpen(label) {
  try {
    localStorage.setItem(FOLDS, JSON.stringify(label ? { [label]: true } : {}));
  } catch {
    // Only this page remembers it.
  }
}

// A group's pages slide open or shut, quickly: down the side the tray grows from nothing and
// the entries below move with it; across the top the menu fades in just under its entry. No
// movement at all for people who ask for less.
const SLIDE_MS = 140;

function slide(inner, open) {
  for (const running of inner.getAnimations?.() ?? []) running.cancel();
  const still = typeof matchMedia === "undefined" || matchMedia("(prefers-reduced-motion: reduce)").matches
    || typeof inner.animate !== "function";
  if (still) {
    inner.hidden = !open;
    return;
  }
  const across = navLayout() === "top" && matchMedia("(min-width: 56.2em)").matches;
  inner.hidden = false;
  const height = `${inner.scrollHeight}px`;
  const shut   = across ? { opacity: 0, transform: "translateY(-4px)" }
                        : { height: "0px", paddingTop: "0px", paddingBottom: "0px", opacity: 0 };
  const shown  = across ? { opacity: 1, transform: "none" } : { height, opacity: 1 };
  inner.style.overflow = "hidden";
  const motion = inner.animate(open ? [shut, shown] : [shown, shut],
                               { duration: open ? SLIDE_MS : SLIDE_MS - 30, easing: "ease-out" });
  motion.onfinish = () => {
    inner.style.overflow = "";
    if (!open) inner.hidden = true;
  };
  motion.oncancel = () => { inner.style.overflow = ""; };
}

function groupOf(pages, current, label = "", icon = "") {
  const group = element("div", "bar-group");
  if (!label) {
    group.append(...pages.map((page) => pageLink(page, current)));
    return group;
  }
  // A named group folds into one entry; it opens on a click, folding whichever other group was
  // open (even the one holding the page shown). It starts open when it holds the page shown,
  // or else when it was the one left open in this browser.
  group.classList.add("named");
  group.setAttribute("role", "group");
  group.setAttribute("aria-label", label);
  const inner  = element("div", "bar-sub");
  inner.id     = `bar-sub-${label.toLowerCase()}`;
  inner.append(...pages.map((page) => pageLink(page, current)));
  const toggle = entry("button", icon, label);
  toggle.classList.add("bar-toggle");
  toggle.setAttribute("aria-controls", inner.id);
  const show = (open, animated = false) => {
    if (animated) slide(inner, open);
    else {
      for (const running of inner.getAnimations?.() ?? []) running.cancel();
      inner.hidden = !open;
    }
    toggle.setAttribute("aria-expanded", String(open));
    toggle.title = `${open ? "Fold" : "Show"} ${label}: ${pages.map((page) => page[4] || page[1]).join(", ")}`;
  };
  const here = pages.some(([id]) => id === current);
  namedGroups.push({ label, show, here, left: Boolean(openGroups()[label]), open: () => !inner.hidden });
  toggle.addEventListener("click", (event) => {
    event.stopPropagation();
    const open = inner.hidden;
    for (const other of namedGroups) if (other.show !== show && other.open()) other.show(false, true);
    show(open, true);
    if (navLayout() !== "top") rememberOpen(open ? label : "");
  });
  // Across the top a group is a menu: a click elsewhere or Escape closes it.
  closeOnOutside(group, () => { if (navLayout() === "top" && !inner.hidden) show(false, true); });
  group.append(toggle, inner);
  return group;
}

// What the bar's late parts looked like on the last page (the organization's badge, Admin,
// Sign in or out), so the next page draws them at once and nothing moves when the server
// answers. Only how the bar looks is kept, nothing that grants anything.
const BAR_STORAGE = "antsible-bar";

function lastBar() {
  try {
    return JSON.parse(localStorage.getItem(BAR_STORAGE) ?? "{}") ?? {};
  } catch {
    return {};
  }
}

function keepBar(change) {
  try {
    localStorage.setItem(BAR_STORAGE, JSON.stringify({ ...lastBar(), ...change }));
  } catch {
    // The next page fills these in when the server answers.
  }
}

// The Admin group shows only to those it is for; the pages themselves check access again.
async function adminEntries(group) {
  const [session, { organizations, admin }] = await Promise.all([readSession(), readOrganizations()]);
  const server = Boolean(session.admin || admin);
  showAdmin(group, { server, config: server || organizations.some((organization) => organization.admin) });
}

function showAdmin(group, { server = false, config = false }) {
  group.querySelector("#nav-organizations").hidden = !server;
  group.querySelector("#nav-server").hidden = !server;
  group.querySelector("#nav-config").hidden = !config;
  group.hidden = !server && !config;
  keepBar({ admin: { server, config } });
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
async function organizationEntry(button) {
  const { organizations } = await readOrganizations();
  const chosen = chosenOrganization(organizations);
  for (const [id, , address] of PAGES) {
    document.getElementById(`nav-${id}`).href = inOrganization(address, chosen);
  }
  const current = organizations.find((organization) => organization.slug === chosen);
  if (current) {
    await syncAccent(current);
    document.querySelector(".color-menu")?.prepend(accentRow(current, schemeName));
  }
  if (!hasOrganizations(organizations)) {
    button.hidden = true;
    keepBar({ organization: null });
    return;
  }
  showOrganization(button, current.name);
  keepBar({ organization: current.name });
  const menu = organizationMenu(organizations, chosen);
  menu.hidden = true;
  document.body.append(menu);
  opensMenu(button, menu);
}

// The organization's badge: its initials alone, its name the tooltip.
function showOrganization(button, name) {
  button.hidden = !name;
  if (!name) return;
  button.title = `Organization: ${name}`;
  button.setAttribute("aria-label", button.title);
  button.replaceChildren(element("span", "org-badge", initials(name)));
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

// Sign out (with who is signed in) or Sign in, or nothing when no one signs in.
function accountPart(account) {
  if (account?.user) {
    const button = entry("button", "signOut", "Sign out");
    button.title = `Signed in as ${account.user}`;
    button.addEventListener("click", signOut);
    return button;
  }
  if (account?.signIn) {
    const link = entry("a", "signIn", "Sign in");
    link.href  = "login.html";
    return link;
  }
  return element("span", "account-slot");
}

async function accountEntry(slot) {
  const { user, required, methods, oidc } = await readSession();
  const account = { user: user || "", signIn: !user && Boolean(required || methods.length || oidc) };
  keepBar({ account });
  slot.replaceWith(accountPart(account));
}

export function drawNavbar(current) {
  startTooltips();
  colorBrandName();
  installKeys(PAGES, () => new URLSearchParams(location.search).get("org") ?? "");
  const bar    = document.getElementById("slim-bar");
  const menu   = colorMenu();
  const spring = element("span", "spring");
  spring.setAttribute("aria-hidden", "true");
  const last   = lastBar();
  const admin  = groupOf(ADMIN, current, "Admin", "admin");
  showAdmin(admin, last.admin ?? {});
  // Drawn at once as they were on the last page; the server's answer corrects them.
  const organization = element("button", "bar-entry org-entry");
  organization.type  = "button";
  showOrganization(organization, last.organization ?? "");
  const account = accountPart(last.account);
  const settings = groupOf([PROFILE], current, "Settings", "settings");
  settings.querySelector(".bar-sub").prepend(colorButton(menu));
  const groups = GROUPS.map((pages) => groupOf(pages, current));
  groups.splice(1, 0, groupOf(RESOURCES, current, "Resources", "resources"));
  groups.splice(3, 0, groupOf(OVERSIGHT, current, "Oversight", "oversight"));
  bar.append(organization, ...groups, spring, admin, settings,
             pageLink(GUIDE, current), account, hideButton(bar));
  // One group open to start (none across the top): the one holding this page, or else the one
  // left open.
  showLayout(navLayout());
  readLayout();
  document.body.append(menu);
  applyFolding();
  accountEntry(account).catch(() => {});
  organizationEntry(organization).catch(() => {});
  adminEntries(admin).catch(() => {});
}
