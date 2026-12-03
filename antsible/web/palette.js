// The keyboard: Ctrl+K (or ⌘K) opens a palette that goes anywhere (pages, templates,
// workflows, inventories, hosts, recent runs, Guide pages) by typing a few letters; / goes to
// the page's search box; ? lists every shortcut. None of them fire while typing in a field.

// =============================================================================
// Imports
// =============================================================================

import { regexToggle }   from "./search.js";
import { element }        from "./dom.js";
import { dateText }       from "./format.js";
import { inOrganization } from "./orgs.js";


// =============================================================================
// Constants
// =============================================================================

const MAX_SHOWN = 40;

// Among equally good matches: pages first, then templates and workflows, the rest after.
const KIND_WEIGHT = { Page: 0, Template: 0.5, Workflow: 0.5, Inventory: 1, Guide: 1.5, Run: 2, Host: 2.5 };

export const SHORTCUTS = [
  ["Ctrl+K", "Go anywhere: pages, templates, workflows, inventories, hosts, runs, Guide pages"],
  ["/", "Search on this page"],
  ["?", "These shortcuts"],
  ["Esc", "Close a menu, a pop-up or the palette"],
  ["Ctrl+S", "Save, in the code editor (:w with Vim keys)"],
  ["A", "In the workflow builder: add a step after the chosen one"],
  ["N", "In the workflow builder: add a note"],
  ["Delete", "In the workflow builder: remove the chosen step or connection"],
  ["Arrow keys", "On a panel's grip: swap it with its neighbour"],
];


// =============================================================================
// Helpers
// =============================================================================

const typing = (target) => target instanceof HTMLElement
  && (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName) || target.closest(".cm-editor"));

// How well a text matches what was typed: every word found, earlier and at word starts first.
export function score(text, wanted) {
  const words = wanted.toLowerCase().split(/\s+/).filter(Boolean);
  const plain = text.toLowerCase();
  let total = 0;
  for (const word of words) {
    const at = plain.indexOf(word);
    if (at < 0) return -1;
    total += at === 0 ? 0 : /[\s/·:-]/.test(plain[at - 1]) ? 1 : 3;
  }
  return total + plain.length / 1000;
}

async function json(path) {
  try {
    const reply = await fetch(path);
    return reply.ok ? await reply.json() : null;
  } catch {
    return null;
  }
}

// Everything the palette can go to, read when it first opens.
async function gather(pages, organization) {
  const at = (path) => inOrganization(path, organization);
  const items = pages.map(([, label, address, , title]) => ({ kind: "Page", text: title ?? label, address: at(address) }));
  const [templates, workflows, inventories, hosts, runs, contents] = await Promise.all([
    json(at("api/templates")), json(at("api/workflows")), json(at("api/inventories")), json(at("api/hosts")),
    json(at("api/runs")), fetch("guide/contents.md").then((reply) => (reply.ok ? reply.text() : "")).catch(() => "")]);
  for (const item of templates ?? []) {
    items.push({ kind: "Template", text: `${item.name} · ${item.project_name ?? item.project}`,
                 address: `${at("launch.html")}#${encodeURIComponent(item.project)}/${encodeURIComponent(item.slug)}` });
  }
  for (const item of workflows ?? []) {
    items.push({ kind: "Workflow", text: `${item.name} · ${item.project}`,
                 address: `${at("launch.html")}#w:${encodeURIComponent(item.project)}/${encodeURIComponent(item.slug)}` });
  }
  for (const item of inventories?.inventories ?? []) {
    items.push({ kind: "Inventory", text: item.name, address: `${at("inventory.html")}#${encodeURIComponent(`i:${item.slug}`)}` });
  }
  for (const item of (hosts?.hosts ?? []).slice(0, 2000)) {
    items.push({ kind: "Host", text: item.name, address: `${at("host.html")}#${encodeURIComponent(item.name)}` });
  }
  for (const item of (Array.isArray(runs) ? runs : []).slice(0, 50)) {
    const when = dateText(item.started);
    items.push({ kind: "Run", text: `${item.template ?? item.playbook} · ${when} · ${item.outcome}`,
                 address: `${at("run.html")}#${encodeURIComponent(item.id)}` });
  }
  for (const [, text, page] of contents.matchAll(/\[([^\]]+)\]\(([a-z0-9-]+)\.md\)/g)) {
    items.push({ kind: "Guide", text, address: `guide.html#${page}` });
  }
  return items;
}


// =============================================================================
// Core logic
// =============================================================================

function shortcutsDialog() {
  const dialog = element("dialog", "confirm-dialog shortcuts");
  const list = element("dl", "facts");
  for (const [keys, what] of SHORTCUTS) list.append(element("dt", "mono", keys), element("dd", "", what));
  const close = element("button", "button", "Close");
  close.addEventListener("click", () => dialog.close());
  const actions = element("div", "form-actions");
  actions.append(close);
  dialog.append(element("h2", "", "Keyboard shortcuts"), list, actions);
  dialog.addEventListener("close", () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
}

function openPalette(pages, organization) {
  const dialog = element("dialog", "palette");
  const box = element("input", "field");
  box.placeholder = "Go to a page, template, host, run…";
  box.setAttribute("aria-label", "Go to");
  box.setAttribute("role", "combobox");
  box.setAttribute("aria-expanded", "true");
  const list = element("ul", "palette-list");
  list.id = "palette-list";
  list.setAttribute("role", "listbox");
  box.setAttribute("aria-controls", list.id);
  const said = element("p", "small muted", "Reading…");
  const line = element("div", "search-with-toggle");
  line.append(box);
  dialog.append(line, said, list);
  document.body.append(dialog);
  dialog.addEventListener("close", () => dialog.remove());
  dialog.addEventListener("click", (event) => { if (event.target === dialog) dialog.close(); });
  dialog.showModal();
  const mode = regexToggle(box, () => draw());
  let items = [];
  let shown = [];
  let active = 0;
  const go = (item) => { location.href = item.address; };
  function draw() {
    const wanted = box.value.trim();
    // Wildcards or a regular expression (search.js) narrow the list; plain words rank it too.
    const test   = mode.test();
    const plain  = !mode.regex() && !/[*?]/.test(wanted);
    shown = (wanted ? items.map((item) => [plain ? score(item.text, wanted) : test(item.text) ? 0 : -1, item])
      .filter(([found]) => found >= 0)
      .map(([found, item]) => [found + (KIND_WEIGHT[item.kind] ?? 2), item])
      .sort((a, b) => a[0] - b[0]).map(([, item]) => item) : items.filter((item) => item.kind === "Page"))
      .slice(0, MAX_SHOWN);
    active = Math.min(active, Math.max(shown.length - 1, 0));
    list.replaceChildren(...shown.map((item, index) => {
      const row = element("li", index === active ? "active" : "");
      row.id = `palette-${index}`;
      row.setAttribute("role", "option");
      row.setAttribute("aria-selected", String(index === active));
      row.append(element("span", "small muted palette-kind", item.kind), element("span", "", item.text));
      row.addEventListener("mousedown", (event) => { event.preventDefault(); go(item); });
      return row;
    }));
    said.hidden = Boolean(shown.length);
    if (!shown.length) said.textContent = items.length ? "Nothing matches." : "Reading…";
    if (shown.length) box.setAttribute("aria-activedescendant", `palette-${active}`);
  }
  box.addEventListener("input", () => { active = 0; draw(); });
  box.addEventListener("keydown", (event) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (shown.length) active = (active + (event.key === "ArrowDown" ? 1 : shown.length - 1)) % shown.length;
      draw();
      list.querySelector(".active")?.scrollIntoView({ block: "nearest" });
    } else if (event.key === "Enter" && shown[active]) {
      event.preventDefault();
      go(shown[active]);
    }
  });
  draw();
  gather(pages, organization).then((found) => { items = found; draw(); });
}

// Listen for the shortcuts on this page. ``pages`` are the bar's pages; ``organization``
// returns the one being worked in.
export function installKeys(pages, organization) {
  document.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
      event.preventDefault();
      if (!document.querySelector("dialog.palette")) openPalette(pages, organization());
      return;
    }
    if (event.ctrlKey || event.metaKey || event.altKey || typing(event.target) || document.querySelector("dialog[open]")) return;
    if (event.key === "?" || (event.key === "/" && event.shiftKey)) {
      event.preventDefault();
      shortcutsDialog();
    } else if (event.key === "/") {
      const search = document.querySelector("input[type=search], input[placeholder^='Search'], input[placeholder^='Find']");
      if (search) {
        event.preventDefault();
        search.focus();
      }
    }
  });
}
