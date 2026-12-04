// The config file reference beside the code editor. guide/config-reference.md documents every
// kind of config file in a table of its settings; this reads those tables into keys (where each
// one goes in the YAML, its type, values, default and what it does) and, in the editor: opens
// the kind's section in a panel, offers the settings that fit where the cursor is ("Add a
// setting", and as a key is typed), and says what the setting under the cursor does.
//
// The Guide page stays the one place the settings are written down: nothing here lists them.

// =============================================================================
// Imports
// =============================================================================

import { element, setText }       from "./dom.js";
import { exampleKindOf }          from "./examples.js";
import { renderMarkdown, slug }   from "./markdown.js";
import { pickOne }                from "./pickmany.js";


// =============================================================================
// Constants
// =============================================================================

const PAGE          = "config-reference";
const OPEN_STORAGE  = "antsible-editor-reference";
const RIGHT_FROM_PX = 900;
const MAX_SUGGESTED = 8;

// Where each kind's settings are in the reference. ``section`` is the heading its link and
// panel open at; each part is a table (``table``, counted from 0 in its section) whose settings
// sit under ``under`` in the file. ``strip`` keeps only the settings inside that one, without
// its name (a project's ``repositories`` take what ``repository`` takes); ``pick`` keeps only
// those starting so; ``except`` leaves some out.
const TEMPLATE_PARTS = [
  { section: "survey-questions", under: "survey.<q>" },
  { section: "option-sources",   under: "survey.<q>.options" },
  { section: "presets",          under: "presets.<p>" },
];
const INVENTORY = { section: "inventories-name-inventory-yml", parts: [{ section: "inventories-name-inventory-yml" }] };
const KINDS = {
  "instance"          : { section: "instance-yml", parts: [{ section: "instance-yml" }] },
  "organization"      : { section: "org-yml", parts: [{ section: "org-yml" }] },
  "credentials"       : { section: "credentials-yml", parts: [{ section: "credentials-yml" },
                                                              { section: "credentials-yml", table: 1, under: "credentials.<c>" }] },
  "credential"        : { section: "credentials-d-name-yml", parts: [{ section: "credentials-yml", table: 1 }] },
  "credential-type"   : { section: "credential-types-type-yml", parts: [{ section: "credential-types-type-yml" }] },
  "library"           : { section: "library-yml", parts: [{ section: "library-yml" }] },
  "environment"       : { section: "environments-name-yml", parts: [{ section: "environments-name-yml" }] },
  "inventory"         : INVENTORY,
  "inventory-source"  : INVENTORY,
  "inventory-filtered": INVENTORY,
  "inventory-combined": INVENTORY,
  "inventory-sources" : INVENTORY,
  // A schedule that reads an inventory takes a project schedule's settings, with read in place
  // of run or workflow, and no launch values or answers.
  "inventory-read"    : { section: "schedules-name-yml-organization", parts: [
    { section: "schedules-name-yml-organization" },
    { section: "schedules-name-yml-project",
      except: ["run", "workflow", "read", "limit", "tags", "skip_tags", "check", "diff", "verbosity", "vars", "answers"] },
  ] },
  "project"           : { section: "project-yml", parts: [{ section: "project-yml" },
                                                          { section: "project-yml", strip: "repository", under: "repositories.<r>" }] },
  "template"          : { section: "templates-name-yml", parts: [{ section: "templates-name-yml" }, ...TEMPLATE_PARTS] },
  // A workflow's survey, presets, notify and webhook are a template's.
  "workflow"          : { section: "workflows-name-yml", parts: [
    { section: "workflows-name-yml" }, { section: "steps", under: "steps.<s>" }, ...TEMPLATE_PARTS,
    { section: "templates-name-yml", pick: ["notify.", "webhook."] },
  ] },
  "schedule"          : { section: "schedules-name-yml-project", parts: [{ section: "schedules-name-yml-project" }] },
  "preferences"       : { section: "preferences-method-name-yml", parts: [{ section: "preferences-method-name-yml" }] },
  // The pieces of a template or workflow kept as a folder (templates/<name>.d/survey.d/…).
  "survey-question"   : { section: "survey-questions", parts: [{ section: "survey-questions" },
                                                               { section: "option-sources", under: "options" }] },
  "preset"            : { section: "presets", parts: [{ section: "presets" }] },
  "step"              : { section: "steps", parts: [{ section: "steps" }] },
};

// Pieces examples.js has no example of, but the reference covers.
const PIECES = [
  [/^orgs\/[^/]+\/projects\/[^/]+\/(?:templates|workflows)\/(?:[^/]+\/)*[^/]+\.d\/survey\.d\/[^/]+\.ya?ml$/, "survey-question"],
  [/^orgs\/[^/]+\/projects\/[^/]+\/(?:templates|workflows)\/(?:[^/]+\/)*[^/]+\.d\/presets\.d\/[^/]+\.ya?ml$/, "preset"],
  [/^orgs\/[^/]+\/projects\/[^/]+\/workflows\/(?:[^/]+\/)*[^/]+\.d\/steps\.d\/[^/]+\.ya?ml$/, "step"],
];

// A key at the start of a YAML line: plain, or quoted; then a colon and a space or the end.
const KEY_LINE = /^("[^"]*"|'[^']*'|[^\s:#"'][^:#]*?)[ \t]*:(?:[ \t]+(.*)|$)/;
// A key being typed at the start of a line, the cursor after it.
const TYPING   = /^( *)(-[ ]+)?([A-Za-z_][\w.-]*)$/;

let referenceText = null;


// =============================================================================
// Helpers
// =============================================================================

// Markdown inline text as plain words: code marks, emphasis and links taken off.
function plain(text) {
  return text.replace(/!?\[([^\]]*)\]\([^)\s]+\)/g, "$1").replace(/\*\*([^*]+)\*\*/g, "$1")
    .replace(/\*([^*\s][^*]*)\*/g, "$1").replace(/`([^`]+)`/g, "$1").trim();
}

// A table row's cells, split as markdown.js splits them, so rows are counted the same.
function cells(line) {
  return line.trim().replace(/^\||\|$/g, "").split("|").map((cell) => cell.trim());
}

// "sources[].name" into ["sources", "[]", "name"]; "fields.<f>.label" into ["fields", "*", "label"].
export function tokensOf(path) {
  return path.split(".").flatMap((part) => (part.endsWith("[]") ? [part.slice(0, -2), "[]"]
    : [/^<[^>]*>$/.test(part) ? "*" : part]));
}

// The other way, for showing a path.
function pathOf(tokens) {
  return tokens.reduce((path, token) => (token === "[]" ? `${path}[]`
    : `${path ? `${path}.` : ""}${token === "*" ? "<name>" : token}`), "");
}

// The first sentence of a description, for a list of choices.
export function shortOf(description) {
  const first = description.match(/^.*?[.!?](?=\s|$)/)?.[0] ?? description;
  return first.length > 90 ? `${first.slice(0, 88)}…` : first;
}

// One YAML line, as far as finding where the cursor is needs: its indent; whether it starts a
// list item ("- "), and the column its content starts at; the key it sets, and whether its
// value is empty (the line holds what follows, indented). Blank lines and comments are null.
export function readLine(text) {
  const indent = text.match(/^ */)[0].length;
  let rest = text.slice(indent);
  if (!rest || rest.startsWith("#")) return null;
  if (/^(---|\.\.\.)(\s|$)/.test(rest)) return { document: true, indent, content: indent };
  let dash    = false;
  let content = indent;
  const item  = /^-(?: +|$)/.exec(rest);
  if (item) {
    dash    = true;
    content = indent + Math.max(item[0].length, 2);
    rest    = rest.slice(item[0].length);
  }
  const found = KEY_LINE.exec(rest);
  const value = (found?.[2] ?? "").replace(/(^|\s)#.*$/, "").trim();
  return { indent, dash, content, key: found ? found[1].replace(/^(["'])(.*)\1$/, "$2") : null,
           empty: Boolean(found) && !value, bare: !rest.trim() };
}


// =============================================================================
// Reading the reference
// =============================================================================

// Every section of the reference by its heading's anchor (as the Guide makes it), each with its
// tables of settings. A row is {names, type, required, values, choices, default, description,
// row}; ``row`` is its place in the table, as the Guide draws it.
export function parseReference(text) {
  const sections = new Map();
  const lines = text.replace(/\r/g, "").split("\n");
  let current = null;
  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index];
    if (line.startsWith("```")) {
      index += 1;
      while (index < lines.length && !lines[index].startsWith("```")) index += 1;
      continue;
    }
    const heading = line.match(/^(#{1,4})\s+(.*)$/);
    if (heading) {
      current = { anchor: slug(heading[2]), title: plain(heading[2]), tables: [] };
      if (!sections.has(current.anchor)) sections.set(current.anchor, current);
      continue;
    }
    if (!current || !line.startsWith("|") || !/^\|?\s*:?-{3,}/.test(lines[index + 1] ?? "")) continue;
    const head = cells(line).map((cell) => cell.toLowerCase());
    const column = (row, name) => row[head.indexOf(name)] ?? "";
    const rows = [];
    for (index += 2; index < lines.length && lines[index].startsWith("|"); index += 1) {
      const row = cells(lines[index]);
      rows.push({
        names      : [...column(row, "setting").matchAll(/`([^`]+)`/g)].map((match) => match[1]),
        type       : plain(column(row, "type")),
        required   : plain(column(row, "required")),
        values     : plain(column(row, "values")),
        choices    : [...column(row, "values").matchAll(/`([^`]+)`/g)].map((match) => match[1]),
        default    : plain(column(row, "default")),
        description: plain(column(row, "what it does")),
        row        : rows.length,
      });
    }
    index -= 1;
    current.tables.push(rows);
  }
  return sections;
}

// Which kind of file the reference has a section on, by its path (and, for an inventory, its
// text): a kind of examples.js, a piece of a template or workflow folder, or "" for none (a
// hosts file is Ansible's own).
export function referenceKindOf(path, text = "") {
  const kind = exampleKindOf(path, text);
  if (KINDS[kind]) return kind;
  return PIECES.find(([pattern]) => pattern.test(path ?? ""))?.[1] ?? "";
}

// The settings a kind of file takes, from the parsed reference: {kind, section, title, keys},
// each key {path, tokens, key, type, required, values, choices, default, description, section,
// table, row, retired}. Null when the reference has nothing on the kind.
export function settingsFor(kind, sections) {
  const spec = KINDS[kind];
  const home = spec && sections.get(spec.section);
  if (!home) return null;
  const keys = [];
  const seen = new Set();
  for (const part of spec.parts) {
    const table = sections.get(part.section)?.tables[part.table ?? 0] ?? [];
    for (const row of table) {
      for (const name of row.names) {
        let path = name;
        if (part.strip) {
          if (!path.startsWith(`${part.strip}.`)) continue;
          path = path.slice(part.strip.length + 1);
        }
        if (part.pick && !part.pick.some((start) => path.startsWith(start))) continue;
        if (part.except?.includes(path)) continue;
        const full   = part.under ? `${part.under}.${path}` : path;
        const tokens = tokensOf(full);
        if (seen.has(tokens.join("."))) continue;
        seen.add(tokens.join("."));
        const { names, ...facts } = row;
        keys.push({ ...facts, path: full, tokens, key: tokens.at(-1), section: part.section,
                    table: part.table ?? 0, retired: /^No longer used/.test(row.description) });
      }
    }
  }
  return { kind, section: spec.section, title: home.title, keys };
}

// Whether ``tokens`` go on below ``context``: "*" in the reference stands for any name.
function below(tokens, context) {
  return tokens.length > context.length
    && context.every((token, index) => tokens[index] === token || (tokens[index] === "*" && token !== "[]"));
}

// The settings that go at ``context`` (a path such as ["sources", "[]"]), in the reference's
// order. A setting named only by what is inside it (``retention`` of ``retention.runs.days``)
// is there too, as a mapping (or list) with no row of its own.
export function keysAt(settings, context) {
  const found = new Map();
  for (const entry of settings?.keys ?? []) {
    if (!below(entry.tokens, context)) continue;
    const key = entry.tokens[context.length];
    if (key === "*" || key === "[]") continue;
    if (entry.tokens.length === context.length + 1) {
      found.set(key, entry);
      continue;
    }
    if (found.has(key)) {
      found.get(key).inside?.add(entry.tokens[context.length + 1] === "[]" ? entry.tokens[context.length + 2] : entry.tokens[context.length + 1]);
      continue;
    }
    const tokens = [...context, key];
    const list   = entry.tokens[context.length + 1] === "[]";
    const inside = new Set([entry.tokens[context.length + (list ? 2 : 1)]]);
    found.set(key, { path: pathOf(tokens), tokens, key, type: list ? "list" : "mapping", required: "", values: "",
                     choices: [], default: "", inside, implied: true, retired: false,
                     get description() { return `Holds ${[...inside].filter((name) => name !== "*").join(", ") || "settings"}.`; } });
  }
  return [...found.values()];
}

// The setting ``key`` at ``context``, or null when the reference does not know it there.
export function keyAt(settings, context, key) {
  return keysAt(settings, context).find((entry) => entry.key === key) ?? null;
}

// Where in the YAML a line is, worked out from the lines above it alone (so it stays cheap as
// the file grows): ``lineAt(n)`` is the text of line n (from 1). On a blank line the cursor's
// ``column`` says the level. Gives {path, column, item}: the keys holding the line (a list's
// key followed by "[]", as in the reference), the column its keys start at, and the column of
// the "- " of the list item it is in (null when it is not in one); null when the line is inside
// a value rather than a mapping.
export function contextAt(lineAt, number, column = 0) {
  const here = readLine(lineAt(number) ?? "");
  const path = [];
  let item   = here?.dash ? here.indent : null;
  let list   = Boolean(here?.dash);
  let at     = here ? (here.dash ? here.indent : here.content) : column;
  const keys = here && !here.document ? here.content : column;
  for (let line = number - 1; line >= 1 && (list || at > 0); line -= 1) {
    const above = readLine(lineAt(line) ?? "");
    if (!above) continue;
    if (above.document) break;
    if (!list) {
      if (above.content > at) continue;
      if (above.content === at) {
        // The first line of the list item this one is in.
        if (above.dash) {
          if (!path.length && item === null) item = above.indent;
          list = true;
          at   = above.indent;
        }
        continue;
      }
    } else if (above.indent > at || (above.dash && above.indent === at)) {
      // Inside an earlier item of the same list, or that item itself.
      continue;
    }
    // What holds this level: a key with nothing after its colon.
    if (!above.key || !above.empty) return null;
    path.unshift(...(list ? [above.key, "[]"] : [above.key]));
    list = above.dash;
    at   = above.dash ? above.indent : above.content;
  }
  if (list || at > 0) return null;
  return { path, column: keys, item };
}

// The keys already set at the level of line ``number`` (its context), each with its line:
// up and down from the line, stopping where the mapping (or list item) ends.
export function keysBeside(lineAt, lineCount, number, context) {
  const found = new Map();
  const take  = (line, read) => { if (read.key && !found.has(read.key)) found.set(read.key, line); };
  for (let line = number; line >= 1; line -= 1) {
    const read = readLine(lineAt(line) ?? "");
    if (!read) continue;
    if (read.document || read.content < context.column) break;
    if (read.content > context.column) continue;
    take(line, read);
    if (read.dash) break;
  }
  for (let line = number + 1; line <= lineCount; line += 1) {
    const read = readLine(lineAt(line) ?? "");
    if (!read) continue;
    if (read.content > context.column) continue;
    if (read.document || read.content < context.column || read.dash) break;
    take(line, read);
  }
  return found;
}

// The last line of what line ``number`` sets: the lines after it indented deeper (and a list
// written at its own indent, "key:" then "- item").
export function entryEnd(lineAt, lineCount, number, column) {
  let last = number;
  for (let line = number + 1; line <= lineCount; line += 1) {
    const read = readLine(lineAt(line) ?? "");
    if (!read) continue;
    if (read.document || !(read.indent > column || (read.dash && read.indent === column))) break;
    last = line;
  }
  return last;
}

// What a new setting is written as at ``column``: "key: " and its default when it has one
// that is a plain value; a mapping or list opens on the next line. ``select`` is the part
// (from, to) left chosen, so typing replaces a default.
export function settingText(entry, column) {
  const inner = " ".repeat(column + 2);
  if (entry.type === "mapping") return { text: `${entry.key}:\n${inner}`, select: null };
  if (entry.type === "list") return { text: `${entry.key}:\n${inner}- `, select: null };
  const value = entry.default;
  const fits  = entry.type === "true/false" ? /^(true|false)$/.test(value)
    : /number/.test(entry.type) ? /^\d+(\.\d+)?$/.test(value)
    : entry.choices.includes(value);
  const text = `${entry.key}: ${fits ? value : ""}`;
  return { text, select: fits ? [entry.key.length + 2, text.length] : null };
}

// The key being typed at the start of a line, the cursor at ``column`` after it: {word, from}
// or null.
export function typedKey(text, column) {
  if (text.slice(column).trim()) return null;
  const found = TYPING.exec(text.slice(0, column));
  return found ? { word: found[3], from: column - found[3].length } : null;
}


// =============================================================================
// Drawing
// =============================================================================

// The reference, read once a page.
function readReference() {
  if (!referenceText) {
    referenceText = fetch(`guide/${PAGE}.md`)
      .then((reply) => (reply.ok ? reply.text() : Promise.reject(new Error(`The reference could not be read (${reply.status}).`))))
      .then((text) => ({ text, sections: parseReference(text) }))
      .catch((error) => { referenceText = null; throw error; });
  }
  return referenceText;
}

function readOpen() {
  try {
    return localStorage.getItem(OPEN_STORAGE) === "true";
  } catch {
    return false;
  }
}

function keepOpen(open) {
  try {
    localStorage.setItem(OPEN_STORAGE, String(open));
  } catch {
    // Not kept, then.
  }
}

// A setting in a line of words: its path, type, whether it is required, its values and
// default, and what it does.
function describe(entry) {
  const facts = [entry.type, entry.required && entry.required !== "no" ? `required: ${entry.required}` : "",
                 entry.values ? `values: ${entry.values}` : "",
                 entry.default && entry.default !== "—" ? `default: ${entry.default}` : ""].filter(Boolean);
  return [element("code", "", entry.path), facts.length ? ` (${facts.join("; ")})` : "", ` ${entry.description}`];
}

// Guide links in the panel: this page's own headings scroll the panel; other pages open the
// Guide in a new tab, so the text being edited stays.
function linkFor(target) {
  const found = target.match(/^([a-z0-9-]+)\.md(?:#([a-z0-9-]+))?$/);
  return found ? `guide.html#${found[1]}${found[2] ? `/${found[2]}` : ""}` : target;
}

// Add the reference to an open editor, for the file at ``path`` (``text`` as it was opened).
// ``tools`` is the row above the text where "Add a setting" and the link go, ``keyLine`` the
// line under it that says what the setting under the cursor does, ``body`` what holds the text
// (the panel docks at its right, or under it). Gives the editor's hooks: cursor(), typed(),
// key(name) (true when the key was used), hover(place), or null when the reference has nothing
// on this kind of file.
export async function attachReference({ editor, path, text, tools, keyLine, body }) {
  const kind = referenceKindOf(path, text);
  if (!kind) return null;
  let read;
  try {
    read = await readReference();
  } catch {
    return null;
  }
  const { sections, text: whole } = read;
  const settings = settingsFor(kind, sections);
  if (!settings) return null;
  const address = `guide.html#${PAGE}/${settings.section}`;

  const lineAt   = (number) => (number >= 1 && number <= editor.lineCount() ? editor.lineText(number) : "");
  const where    = (line, column) => contextAt(lineAt, line, column);
  // The setting a line sets, when the reference knows it there.
  const settingOn = (line) => {
    const read = readLine(lineAt(line));
    const context = read?.key ? where(line, 0) : null;
    return context ? keyAt(settings, context.path, read.key) : null;
  };

  // ---------------------------------------------------------------- the panel
  const link = element("a", "editor-reference-link", "Reference for this file");
  link.href  = address;
  link.title = `What each setting of ${settings.title} does, beside the text`;
  link.setAttribute("aria-expanded", "false");
  const panel = element("aside", "editor-reference");
  panel.id    = `editor-reference-${Math.random().toString(36).slice(2, 8)}`;
  panel.setAttribute("aria-label", `Reference for ${settings.title}`);
  link.setAttribute("aria-controls", panel.id);
  const close = element("button", "editor-reference-close", "×");
  close.type  = "button";
  close.title = "Close the reference (Escape)";
  close.setAttribute("aria-label", "Close the reference");
  const inGuide = element("a", "small", "Open in the Guide");
  inGuide.href   = address;
  inGuide.target = "_blank";
  inGuide.rel    = "noopener";
  const head  = element("div", "editor-reference-head");
  head.append(element("strong", "", settings.title), inGuide, close);
  const page  = element("div", "guide-article editor-reference-text");
  panel.append(head, page);
  const tables = new Map();
  let drawn    = false;
  let current  = null;

  // The page drawn once, with its ids made the panel's own; each table found by its section.
  function draw() {
    if (drawn) return;
    drawn = true;
    let section = "";
    let count   = 0;
    for (const node of renderMarkdown(whole, { link: linkFor })) {
      if (/^H[1-4]$/.test(node.tagName ?? "") && node.id) {
        section = node.id;
        count = 0;
      }
      if (node.classList?.contains("md-table-holder")) tables.set(`${section}/${count++}`, node);
      if (node.id) node.id = `${panel.id}-${node.id}`;
      page.append(node);
    }
    for (const anchor of page.querySelectorAll("a[href]")) {
      const inside = anchor.getAttribute("href").match(new RegExp(`^guide\\.html#${PAGE}/(.+)$`));
      if (!inside) {
        anchor.target = "_blank";
        anchor.rel    = "noopener";
        continue;
      }
      anchor.addEventListener("click", (event) => {
        if (event.ctrlKey || event.metaKey || event.shiftKey || event.button) return;
        event.preventDefault();
        scrollTo(page.querySelector(`#${CSS.escape(`${panel.id}-${inside[1]}`)}`));
      });
    }
  }
  function scrollTo(node, center = false) {
    if (!node) return;
    const box  = page.getBoundingClientRect();
    const spot = node.getBoundingClientRect();
    if (!center && spot.top >= box.top && spot.bottom <= box.bottom) return;
    page.scrollTop += spot.top - box.top - (center ? (box.height - spot.height) / 3 : 8);
  }

  // At the right of the text when there is room, else under it.
  function dock() {
    const width = body.getBoundingClientRect().width;
    const right = !width || width >= RIGHT_FROM_PX;
    panel.classList.toggle("docked-right", right);
    panel.classList.toggle("docked-below", !right);
    if (right && panel.parentNode !== body) body.append(panel);
    if (!right && panel.previousSibling !== body) body.after(panel);
  }
  function redock() {
    if (!tools.isConnected) removeEventListener("resize", redock);
    else if (panel.isConnected) dock();
  }

  function open(focus = false) {
    draw();
    dock();
    addEventListener("resize", redock);
    link.setAttribute("aria-expanded", "true");
    keyLine.hidden = true;
    keepOpen(true);
    page.scrollTop = 0;
    scrollTo(page.querySelector(`#${CSS.escape(`${panel.id}-${settings.section}`)}`), true);
    current = null;
    follow();
    if (focus) close.focus();
  }

  function shut() {
    panel.remove();
    removeEventListener("resize", redock);
    link.setAttribute("aria-expanded", "false");
    keepOpen(false);
    current = null;
    follow();
    editor.focus();
  }

  link.addEventListener("click", (event) => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.button) return;
    event.preventDefault();
    if (panel.isConnected) shut();
    else open(true);
  });
  close.addEventListener("click", shut);
  panel.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    event.preventDefault();
    event.stopPropagation();
    shut();
  });

  // ------------------------------------------------- what the setting does
  let hovered = null;
  function follow() {
    const { line } = editor.cursor();
    const entry = hovered ?? settingOn(line);
    if (panel.isConnected) {
      if (entry === current) return;
      current = entry;
      page.querySelector(".reference-current")?.classList.remove("reference-current");
      const row = entry?.implied ? null : tables.get(`${entry?.section}/${entry?.table}`)?.querySelectorAll("tbody tr")[entry.row];
      if (!row) return;
      row.classList.add("reference-current");
      scrollTo(row);
      return;
    }
    keyLine.hidden = false;
    keyLine.classList.toggle("muted", !entry);
    if (entry) keyLine.replaceChildren(...describe(entry));
    else setText(keyLine, "Put the cursor on a setting to see what it does, or choose one to add.");
  }

  // ---------------------------------------------------- "Add a setting"
  const options = [];
  const labels  = {};
  let level     = null;
  let present   = new Map();
  const picker  = pickOne({ options, labels, placeholder: "Add a setting…", label: "Add a setting where the cursor is",
                            none: "No settings go here.", change: (key) => choose(key) });
  picker.classList.add("editor-add-setting");
  const box = picker.querySelector("input");
  box.title = "The settings that go where the cursor is; one already set is jumped to";
  // Before the picker draws its list: the settings that fit where the cursor is now.
  picker.addEventListener("focus", () => {
    const { line, column } = editor.cursor();
    level   = where(line, column);
    present = level ? keysBeside(lineAt, editor.lineCount(), line, level) : new Map();
    options.length = 0;
    for (const key of Object.keys(labels)) delete labels[key];
    for (const entry of level ? keysAt(settings, level.path) : []) {
      if (entry.retired) continue;
      options.push(entry.key);
      labels[entry.key] = `${entry.key} · ${shortOf(entry.description)}${present.has(entry.key) ? " (set: go to it)" : ""}`;
    }
  }, true);
  box.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    event.stopPropagation();
    editor.focus();
  });

  function choose(key) {
    picker.set("");
    const entry = level && keyAt(settings, level.path, key);
    if (!entry) return;
    if (present.has(key)) {
      const line = present.get(key);
      editor.select(line, readLine(lineAt(line))?.content + key.length + 1);
      return;
    }
    add(entry, level);
  }

  // Write a new setting where it goes: on the cursor's line when that is empty (or only "- "),
  // else after the setting the cursor is on, with everything inside it.
  function add(entry, context) {
    const { line } = editor.cursor();
    const read = readLine(lineAt(line));
    const { text: written, select } = settingText(entry, context.column);
    if (!read || read.bare) {
      const from = read ? read.content : 0;
      const pad  = read ? "" : " ".repeat(context.column);
      editor.change({ line, from, to: null, insert: pad + written, select: select && select.map((at) => at + pad.length) });
      return;
    }
    const end  = entryEnd(lineAt, editor.lineCount(), line, context.column);
    const pad  = " ".repeat(context.column);
    editor.change({ line: end, from: null, to: null, insert: `\n${pad}${written}`,
                    select: select && select.map((at) => at + 1 + pad.length) });
  }

  // ------------------------------------------- suggestions as a key is typed
  const popup = element("ul", "editor-suggest");
  popup.id    = `${panel.id}-suggest`;
  popup.hidden = true;
  popup.setAttribute("role", "listbox");
  popup.setAttribute("aria-label", "Settings that go here");
  editor.holder.append(popup);
  let suggested = [];
  let active    = 0;
  let typing    = null;

  function hideSuggestions() {
    if (popup.hidden) return;
    popup.hidden = true;
    suggested = [];
    editor.setAria({ "aria-activedescendant": null, "aria-controls": null, "aria-expanded": null });
  }

  function suggest(always = false) {
    const { line, column } = editor.cursor();
    const text  = lineAt(line);
    typing = typedKey(text, column) ?? (always && !text.slice(column).trim() && /^ *(- +)?$/.test(text.slice(0, column))
      ? { word: "", from: column } : null);
    const context = typing && where(line, typing.from);
    if (!context) return hideSuggestions();
    const beside = keysBeside(lineAt, editor.lineCount(), line, context);
    const word   = typing.word.toLowerCase();
    const fits   = keysAt(settings, context.path).filter((entry) => !entry.retired && !beside.has(entry.key));
    suggested = [...fits.filter((entry) => entry.key.toLowerCase().startsWith(word)),
                 ...fits.filter((entry) => !entry.key.toLowerCase().startsWith(word) && entry.key.toLowerCase().includes(word))]
      .slice(0, MAX_SUGGESTED);
    if (!suggested.length || (suggested.length === 1 && suggested[0].key === typing.word && !always)) return hideSuggestions();
    typing.context = context;
    typing.line    = line;
    active = 0;
    drawSuggestions();
  }

  function drawSuggestions() {
    popup.replaceChildren(...suggested.map((entry, index) => {
      const row = element("li", index === active ? "active" : "");
      row.id    = `${popup.id}-${index}`;
      row.setAttribute("role", "option");
      row.setAttribute("aria-selected", String(index === active));
      row.append(element("code", "", entry.key), element("span", "muted", shortOf(entry.description)));
      // Pressed before the editor loses focus.
      row.addEventListener("mousedown", (event) => {
        event.preventDefault();
        take(entry);
      });
      return row;
    }));
    const place = editor.caret();
    popup.hidden = false;
    const room  = editor.holder.clientWidth;
    popup.style.left = `${Math.max(0, Math.min(place.left, room - popup.offsetWidth - 4))}px`;
    const below = place.bottom + 2 + popup.offsetHeight <= editor.holder.clientHeight;
    popup.style.top  = `${below ? place.bottom + 2 : Math.max(0, place.top - popup.offsetHeight - 2)}px`;
    editor.setAria({ "aria-controls": popup.id, "aria-expanded": "true", "aria-activedescendant": `${popup.id}-${active}` });
  }

  function take(entry) {
    const { line, column } = editor.cursor();
    const { text: written, select } = settingText(entry, typing.context.column);
    editor.change({ line, from: typing.from, to: column, insert: written, select });
    hideSuggestions();
  }

  // ------------------------------------------------------------- set up
  tools.hidden = false;
  tools.append(picker, link);
  if (readOpen()) open();
  else follow();

  return {
    // Moving off the word being typed closes the suggestions.
    cursor() {
      if (!popup.hidden) {
        const { line, column } = editor.cursor();
        const word = lineAt(line).slice(typing.from, column);
        if (line !== typing.line || column < typing.from || !/^[\w.-]*$/.test(word)) hideSuggestions();
      }
      follow();
    },
    typed: () => suggest(),
    key(name) {
      if (name === "Ctrl-Space") {
        suggest(true);
        return true;
      }
      if (popup.hidden) return false;
      if (name === "Escape") hideSuggestions();
      else if (name === "Enter" || name === "Tab") take(suggested[active]);
      else {
        active = (active + (name === "ArrowDown" ? 1 : suggested.length - 1)) % suggested.length;
        drawSuggestions();
      }
      return true;
    },
    hover(place) {
      const read = place && readLine(lineAt(place.line));
      const onKey = read?.key && place.column >= read.content && place.column <= read.content + read.key.length;
      const entry = onKey ? settingOn(place.line) : null;
      if (entry === hovered) return;
      hovered = entry;
      follow();
    },
    blur: () => hideSuggestions(),
  };
}
