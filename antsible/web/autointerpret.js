// Auto interpret: a project's playbooks made into templates and its inventory files into
// inventories, many at once, in a wizard in the Projects page's pop-up. Step 1 ticks the
// playbooks no template runs yet, step 2 the inventory files no inventory reads yet, and step 3
// says what each new template runs on and which of its playbook's variables its survey asks for.
// Every file is then saved together, through the one review (filereview.js).
//
// The variables a survey asks for come from a simple reading of the playbook's text, not from
// Ansible (see undefinedVariables): it finds names used in {{ }} that the file itself does not
// define, and leaves the rest to the person, who can drop any of them.

// =============================================================================
// Imports
// =============================================================================

import { dataTable }                              from "./datatable.js";
import { element, emptyState, marchingAnt, setText } from "./dom.js";
import { reviewFiles }                            from "./filereview.js";
import { choice, folderName, folderNameFrom, input, tick } from "./forms.js";
import { plural }                                 from "./format.js";
import { inventoryYaml, newSource }               from "./inventoryform.js";
import { inOrganization }                         from "./orgs.js";
import { namesFromPlaybook, templateYaml }        from "./templateform.js";


// =============================================================================
// Constants
// =============================================================================

const SLUG     = /^[a-z0-9][a-z0-9_-]{0,62}$/;
const VARIABLE = /^[A-Za-z_][A-Za-z0-9_]{0,62}$/;
const STEPS    = ["Playbooks", "Inventories", "What each template uses"];

// Variables Ansible or Jinja always provide, never asked for in a survey.
const MAGIC = new Set([
  "hostvars", "groups", "group_names", "inventory_hostname", "inventory_hostname_short", "inventory_dir",
  "inventory_file", "play_hosts", "playbook_dir", "role_name", "role_names", "role_path", "omit", "item",
  "vars", "lookup", "query", "q", "range", "dict", "lipsum", "cycler", "joiner", "namespace",
  "now", "undef", "loop", "true", "false", "none", "True", "False", "None", "not", "if", "else", "in", "is",
  "and", "or", "defined", "undefined", "super", "self", "varargs", "kwargs", "caller",
]);
// Parts of an inventory file's path that say nothing about which hosts it holds.
const GENERIC = new Set(["inventory", "inventories", "hosts", "host", "main", "all", "default", "ansible"]);
// The keys whose children are variables the file defines itself.
const DEFINING = /^(\s*)(-\s+)?(vars|set_fact|ansible\.builtin\.set_fact|ansible\.legacy\.set_fact):[ \t]*(.*)$/;


// =============================================================================
// Helpers
// =============================================================================

// ``base``, or base 2, base 3… (base_2 with ``join`` "_"): the first not in ``taken``.
function unused(base, taken, join = " ") {
  let found = base;
  for (let count = 2; taken.has(found); count += 1) found = `${base}${join}${count}`;
  return found;
}

// A variable's name as a question's label: app_version is "App version".
export function labelFor(name) {
  const words = name.replace(/_+/g, " ").trim();
  return words ? words[0].toUpperCase() + words.slice(1) : name;
}

const stripStrings = (text) => text.replace(/'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*"/g, " ");

// The names an expression inside {{ }} reads: not attributes (.name), filters or tests
// (| name, is name), calls (name(…)), keyword arguments (name=…), or what literals say.
function namesRead(expression) {
  const found = [];
  const text = stripStrings(expression);
  const pattern = /(\.\s*|\|\s*|\bis\s+(?:not\s+)?)?\b([A-Za-z_][A-Za-z0-9_]*)\b(\s*[(=](?!=))?/g;
  for (const match of text.matchAll(pattern)) {
    const [, before, name, after] = match;
    if (before || after || MAGIC.has(name) || /^\d/.test(name)) continue;
    // A digit just before it (1e5, 0x1f) makes it part of a number.
    if (/[0-9]$/.test(text.slice(0, match.index))) continue;
    found.push(name);
  }
  return found;
}

// The keys of a { a: 1, b: 2 } mapping or a=1 b=2 arguments, after a key on the same line.
function inlineKeys(rest) {
  if (rest.startsWith("{")) return [...stripStrings(rest).matchAll(/([A-Za-z_][A-Za-z0-9_]*)\s*:/g)].map((match) => match[1]);
  return [...stripStrings(rest).matchAll(/(?:^|\s)([A-Za-z_][A-Za-z0-9_]*)=/g)].map((match) => match[1]);
}

// The names a playbook defines itself: keys under vars: and set_fact:, register:, loop_var:,
// vars_prompt's names, and Jinja's {% set %} and {% for %}.
export function definedVariables(text) {
  const lines   = text.split("\n");
  const defined = new Set();
  lines.forEach((line, index) => {
    const found = DEFINING.exec(line);
    if (!found) return;
    const [, indent, dash = "", key, rest] = found;
    const own = indent.length + dash.length;
    if (rest.trim() && !rest.trim().startsWith("#")) {
      inlineKeys(rest.trim()).forEach((name) => defined.add(name));
      return;
    }
    // The block under the key: its children are the lines at the first deeper indent.
    let child = null;
    for (const next of lines.slice(index + 1)) {
      if (!next.trim() || next.trim().startsWith("#")) continue;
      const depth = next.length - next.trimStart().length;
      if (depth <= own) break;
      child ??= depth;
      if (depth !== child) continue;
      const name = /^\s*["']?([A-Za-z_][A-Za-z0-9_]*)["']?\s*:/.exec(next)?.[1];
      if (name && !(key.endsWith("set_fact") && name === "cacheable")) defined.add(name);
    }
  });
  // vars_prompt: a list of questions, each named.
  lines.forEach((line, index) => {
    if (!/^\s*(-\s+)?vars_prompt:\s*$/.test(line)) return;
    const own = line.length - line.trimStart().length;
    for (const next of lines.slice(index + 1)) {
      if (!next.trim()) continue;
      // Its items may sit at its own indent, as YAML allows for a list under a key.
      const depth = next.length - next.trimStart().length;
      if (depth < own || (depth === own && !next.trimStart().startsWith("-"))) break;
      const name = /(?:^\s*-\s+|\{\s*|,\s*)name:\s*["']?([A-Za-z_][A-Za-z0-9_]*)/.exec(next)?.[1];
      if (name) defined.add(name);
    }
  });
  for (const pattern of [/^\s*(?:-\s+)?register:\s*["']?([A-Za-z_][A-Za-z0-9_]*)/gm,
                         /\bloop_var:\s*["']?([A-Za-z_][A-Za-z0-9_]*)/g,
                         /\{%-?\s*set\s+([A-Za-z_][A-Za-z0-9_]*)/g]) {
    for (const match of text.matchAll(pattern)) defined.add(match[1]);
  }
  for (const match of text.matchAll(/\{%-?\s*for\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s*,\s*([A-Za-z_][A-Za-z0-9_]*))?\s+in\b/g)) {
    defined.add(match[1]);
    if (match[2]) defined.add(match[2]);
  }
  return defined;
}

// The variables a playbook reads in {{ }} (or tests or loops over in {% %}) without defining them, in the order first used: what a
// survey would have to ask for. A simple reading, not Ansible's: names given a default
// (| default(…), | d(…)) or tested (is defined) anywhere in the file are taken as optional;
// Ansible's own variables (ansible_*, hostvars, item…) and what the file defines (vars:,
// set_fact:, register:, vars_prompt:, loop_var:, {% set %}, {% for %}) are left out. It does not
// see bare names in when: conditions, nor variables that group_vars, host_vars, vars_files,
// roles or the inventory define: those are offered too, and can be dropped.
export function undefinedVariables(text) {
  const body = text.split("\n").filter((line) => !/^\s*#/.test(line)).join("\n");
  const defined = definedVariables(body);
  const optional = new Set([
    ...[...body.matchAll(/\b([A-Za-z_][A-Za-z0-9_]*)\s*\|\s*(?:default|d)\b/g)].map((match) => match[1]),
    ...[...body.matchAll(/\b([A-Za-z_][A-Za-z0-9_]*)\s+is\s+(?:not\s+)?(?:defined|undefined|none)\b/g)].map((match) => match[1]),
  ]);
  const found = [];
  // What {{ }} prints, and what {% if %}, {% elif %} and {% for … in %} test or go through.
  const expressions = /\{\{-?([\s\S]*?)-?\}\}|\{%-?\s*(?:(?:el)?if\s|for\s[\s\S]*?\sin\s)([\s\S]*?)-?%\}/g;
  for (const match of body.matchAll(expressions)) {
    for (const name of namesRead(match[1] ?? match[2])) {
      if (name.startsWith("ansible_") || defined.has(name) || optional.has(name) || found.includes(name)) continue;
      if (VARIABLE.test(name)) found.push(name);
    }
  }
  return found;
}

// The templates of ``slug`` that run a playbook (one with no repository runs it in any).
export function runBy(book, templates, slug) {
  return templates.filter((item) => item.project === slug && item.playbook === book.path
                                    && (item.repository === book.repository || !item.repository));
}

// Whether an inventory's source reads ``file`` of the project ``slug``; a source naming no
// repository reads the project's first, ``first``.
const reads = (source, file, slug, first) => source.kind === "project" && source.project === slug
  && source.path === file.path && (source.repository || first) === file.repository;

// The inventories that read ``file`` of the project.
export function readBy(file, inventories, slug, first) {
  return inventories.filter((inventory) => (inventory.sources ?? []).some((source) => reads(source, file, slug, first)));
}

// A new inventory's name and folder name from its file's path and the project's name:
// inventory/production.ini in Website is "Website production" and website_production. Parts that
// say nothing (inventory, hosts…) are left out; nothing left is the project's name alone.
export function inventoryNames(path, projectName) {
  const parts = String(path).split("/").map((part) => part.replace(/\.(?:ya?ml|ini|cfg|json|txt)$/i, ""))
    .flatMap((part) => part.split(/[-_.\s]+/)).filter((word) => word && !GENERIC.has(word.toLowerCase()));
  const name = [projectName.trim(), ...parts].filter(Boolean).join(" ");
  return { name, slug: folderNameFrom(name) };
}

// One row per playbook for step 1, ticked unless a template runs it, each with a proposed name
// and file name that clash with nothing already there nor with another row.
export function playbookRows(project, templates, takenFiles = []) {
  const names = new Set(templates.filter((item) => item.project === project.slug).map((item) => item.name));
  const files = new Set([...templates.filter((item) => item.project === project.slug).map((item) => item.slug), ...takenFiles]);
  return (project.playbooks ?? []).map((book) => {
    const users = runBy(book, templates, project.slug);
    const found = namesFromPlaybook(book.path, book.plays.find(Boolean) ?? "");
    const name = unused(found.name || book.path, names);
    const slug = unused(found.slug || "playbook", files, "_");
    names.add(name);
    files.add(slug);
    return { key: `${book.repository}/${book.path}`, repository: book.repository, path: book.path, plays: book.plays,
             runBy: users, chosen: !users.length, name, slug, ownSlug: false, problem: "",
             hosts: null, variables: null, asked: new Set(), cut: false };
  });
}

// One row per inventory file for step 2, ticked unless an inventory reads it, each named.
export function inventoryRows(project, inventories, takenFolders = []) {
  const first = project.repositories?.[0]?.name ?? "";
  const names = new Set(inventories.map((item) => item.name));
  const slugs = new Set([...inventories.map((item) => item.slug), ...takenFolders]);
  return (project.inventory_files ?? []).map((file) => {
    const users = readBy(file, inventories, project.slug, first);
    const found = inventoryNames(file.path, project.name);
    const name = unused(found.name || file.path, names);
    const slug = unused(found.slug || "inventory", slugs, "_");
    names.add(name);
    slugs.add(slug);
    return { key: `${file.repository}/${file.path}`, repository: file.repository, path: file.path, readBy: users,
             chosen: !users.length, name, slug, ownSlug: false, problem: "" };
  });
}

// What stands in the way of the ticked rows being saved, as a sentence by row key: a name or
// file name missing, in the wrong form, already used by something there, or the same as another
// ticked row's. ``kind`` names what the rows make ("template" or "inventory").
export function clashes(rows, { names = [], files = [], kind = "template" } = {}) {
  const found = new Map();
  const chosen = rows.filter((row) => row.chosen);
  const fileWord = kind === "template" ? "file name" : "folder name";
  for (const row of chosen) {
    const name = row.name.trim();
    const say = (text) => { if (!found.has(row.key)) found.set(row.key, text); };
    if (!name) say(`Give the ${kind} a name.`);
    if (!SLUG.test(row.slug)) say(`Give it a ${fileWord} of lowercase letters, digits, dashes and underscores.`);
    if (names.includes(name)) say(`There is already ${kind === "template" ? "a template" : "an inventory"} called ${name}; give this one another name.`);
    if (files.includes(row.slug)) say(`The ${fileWord} ${row.slug} is already used; give this one another.`);
    const twin = chosen.find((other) => other !== row && other.name.trim() === name && name);
    if (twin) say(`${twin.path} would get the same name; give each its own.`);
    const same = chosen.find((other) => other !== row && other.slug === row.slug && row.slug);
    if (same) say(`${same.path} would get the same ${fileWord}; give each its own.`);
  }
  return found;
}

// How near two paths in a repository are: the folders they share from the top, then fewer
// folders between them.
function nearness(from, to) {
  const a = from.split("/").slice(0, -1);
  const b = to.split("/").slice(0, -1);
  let shared = 0;
  while (shared < a.length && shared < b.length && a[shared] === b[shared]) shared += 1;
  return shared * 100 - (a.length - shared) - (b.length - shared);
}

// Which of ``candidates`` (each { value, repository, path }: an inventory that reads a file of
// this project) a playbook's template should run on: the only one, or the one whose file sits
// nearest the playbook, in its own repository first. "" when there is none.
export function nearestInventory(book, candidates) {
  let best = null;
  let score = -Infinity;
  for (const candidate of candidates) {
    const here = (candidate.repository === book.repository ? 10_000 : 0) + nearness(book.path, candidate.path);
    if (here > score) {
      best = candidate;
      score = here;
    }
  }
  return best?.value ?? "";
}

// The template a ticked playbook row makes, as the template form's writer takes it.
// ``inventory`` is an inventory's folder name, or "" for none; ``named`` whether the project
// has several repositories (and the template so says which).
export function templateDraft(row, { inventory = "", named = false } = {}) {
  return {
    name: row.name.trim(), description: "", playbook: row.path, repository: named ? row.repository : "",
    // Forks, become, check and the rest are left out, so the template follows the server's
    // template defaults.
    inventory: "", inventories: inventory ? [inventory] : [], forks: null, become: null, credentials: [], ask: [],
    allow_vars: [], presets: [],
    survey: (row.variables ?? []).filter((name) => row.asked.has(name))
      .map((name) => ({ name, label: labelFor(name), type: "text", required: true })),
    defaults: { limit: "", tags: [], skip_tags: [], check: null, diff: null, verbosity: null, vars: {} },
  };
}

// The inventory a ticked file row makes: one project source, written in the short source: form.
export function inventoryDraft(row, slug, { named = false } = {}) {
  return { name: row.name.trim(), description: "", credentials: [],
           sources: [{ ...newSource("project"), project: slug, repository: named ? row.repository : "", path: row.path }] };
}

// Every file to write, path → text: each ticked file's inventory in
// orgs/<org>/inventories/<folder>/inventory.yml and each ticked playbook's template in
// orgs/<org>/projects/<project>/templates/<file>.yml. ``hostsOf(row)`` is the inventory folder
// name a template runs on, or "".
export function filesToWrite({ organization, project, playbooks, inventories, hostsOf }) {
  const named = (project.repositories ?? []).length > 1;
  const wanted = new Map();
  for (const row of inventories.filter((item) => item.chosen)) {
    wanted.set(`orgs/${organization}/inventories/${row.slug}/inventory.yml`, inventoryYaml(inventoryDraft(row, project.slug, { named })));
  }
  for (const row of playbooks.filter((item) => item.chosen)) {
    wanted.set(`${templateFolder(organization, project.slug)}${row.slug}.yml`,
               templateYaml(templateDraft(row, { inventory: hostsOf(row), named })));
  }
  return wanted;
}

const templateFolder = (organization, slug) => `orgs/${organization}/projects/${slug}/templates/`;

// The file names and folder names already in the config listing's ``paths``, whether or not
// they loaded, so nothing is written over: templates/<name>.yml, a group's <group>/<name>.yml,
// a split <name>.d/…, and each inventories/<folder>/.
export function takenNames(paths, organization, slug) {
  const folder = templateFolder(organization, slug);
  const files = paths.filter((path) => path.startsWith(folder)).map((path) => {
    const rest = path.slice(folder.length);
    return /(?:^|\/)([^/]+)\.d\//.exec(rest)?.[1] ?? rest.split("/").pop().replace(/\.ya?ml$/, "");
  });
  const inventories = `orgs/${organization}/inventories/`;
  const folders = paths.filter((path) => path.startsWith(inventories) && path.slice(inventories.length).includes("/"))
    .map((path) => path.slice(inventories.length).split("/")[0]);
  return { files: [...new Set(files)], folders: [...new Set(folders)] };
}


// =============================================================================
// Core logic
// =============================================================================

// The wizard for ``project`` (its view from api/project) in ``container``; ``done(saved)``
// closes it. ``only``, when given, is a list of playbook keys ("repository/path"): just those
// start ticked, and no inventory file does.
export async function openAutoInterpret(container, organization, project, done, only = null) {
  container.replaceChildren(marchingAnt());
  const optional = (path, fallback) => fetch(inOrganization(path, organization))
    .then((reply) => (reply.ok ? reply.json() : fallback)).catch(() => fallback);
  const [templates, listing, config] = await Promise.all([
    optional("api/templates", []), optional("api/inventories", { inventories: [], can_create: false }),
    optional("api/config", { files: [] })]);
  const { files: takenFiles, folders: takenFolders } = takenNames((config.files ?? []).map((item) => item.path), organization, project.slug);
  const existing = listing.inventories ?? [];
  const named = (project.repositories ?? []).length > 1;
  const first = project.repositories?.[0]?.name ?? "";
  const playbooks   = playbookRows(project, templates, takenFiles);
  const inventories = inventoryRows(project, existing, takenFolders);
  const canMakeInventories = Boolean(listing.can_create);
  if (!canMakeInventories || only) for (const row of inventories) row.chosen = false;
  if (only) for (const row of playbooks) row.chosen = only.includes(row.key);
  const projectNames = templates.filter((item) => item.project === project.slug).map((item) => item.name);
  const projectFiles = [...new Set([...templates.filter((item) => item.project === project.slug).map((item) => item.slug), ...takenFiles])];
  const inventoryNameList = existing.map((item) => item.name);
  const inventoryFolders  = [...new Set([...existing.map((item) => item.slug), ...takenFolders])];
  let step = 0;

  const steps = element("ol", "wizard-steps");
  const body  = element("div", "wizard-body auto-interpret");
  const note  = element("p", "small failed");
  note.hidden = true;
  const back  = element("button", "button", "Back");
  const next  = element("button", "button-primary", "Next");
  const save  = element("button", "button", "Save");
  const look  = element("button", "button", "Review the change");
  const quit  = element("button", "button", "Cancel");
  for (const button of [back, next, save, look, quit]) button.type = "button";
  const actions = element("div", "form-actions");
  actions.append(back, next, save, look, quit);
  // Each step's part is made once and kept, so a table's search and sort survive moving between steps.
  const parts = [element("div"), element("div"), element("div")];
  const tables = [null, null, null];

  function show() {
    container.replaceChildren(steps, body, note, actions);
    draw();
  }

  // A tick in a row's first column, for a table without one of its own.
  function rowTick(row, label) {
    const box = element("input");
    box.type = "checkbox";
    box.checked = row.chosen;
    box.setAttribute("aria-label", label);
    box.addEventListener("change", () => {
      row.chosen = box.checked;
      box.closest("tr")?.classList.toggle("auto-off", !row.chosen);
      updateCount();
    });
    return box;
  }

  // The Name and File name boxes of a row; the file name follows the name until typed in.
  // The row's problem, if any, is said under the name.
  function nameBox(row, placeholder) {
    const cell = element("div", "auto-name");
    const box = input(row.name, placeholder, { label: `Name for ${row.path}` });
    const said = element("p", "small failed auto-problem", row.problem);
    said.hidden = !row.problem;
    box.addEventListener("input", () => {
      row.name = box.value;
      row.problem = "";
      said.hidden = true;
      if (!row.ownSlug) {
        row.slug = folderNameFrom(box.value);
        const file = box.closest("tr")?.querySelector(".folder-name-box");
        if (file) file.value = row.slug;
      }
    });
    cell.append(box, said);
    return cell;
  }

  function slugBox(row, label) {
    const box = folderName(input(row.slug, "", { label: `${label} for ${row.path}` }));
    box.addEventListener("input", (event) => {
      row.slug = box.value.trim();
      if (event.isTrusted) row.ownSlug = Boolean(box.value);
      row.problem = "";
      const said = box.closest("tr")?.querySelector(".auto-problem");
      if (said) said.hidden = true;
    });
    return box;
  }

  // Select all (the rows not made already) / Select none, for the rows of a step's table.
  function allOrNone(rows, which) {
    const all  = element("button", "button", "Select all");
    const none = element("button", "button", "Select none");
    for (const [button, value] of [[all, true], [none, false]]) {
      button.type = "button";
      button.title = value ? "Tick every row not already made: those that have a template or an inventory stay as they are" : "Untick every row";
      button.addEventListener("click", () => {
        // Select all leaves alone what a template runs or an inventory reads already: ticking
        // those would make a second one.
        for (const row of rows) if (!value || !(row.runBy ?? row.readBy ?? []).length) row.chosen = value;
        tables[which].draw(rows);
        updateCount();
      });
    }
    const group = element("span", "auto-all");
    group.append(all, none);
    return group;
  }

  const repositoryColumn = named ? [{ key: "repository", label: "Repository", className: "small", value: (row) => row.repository }] : [];
  const repositoryFilter = named ? [{ key: "repository", label: "Repository", options: (found) => [...new Set(found.map((row) => row.repository))].sort().map((name) => [name, name]),
                                      match: (row, value) => row.repository === value }] : [];

  function drawPlaybooks() {
    const [part] = parts;
    if (!tables[0]) {
      const holder = element("div");
      part.append(element("p", "small muted", "Each ticked playbook becomes a template of its own, named after its first play. "
                          + "Playbooks a template already runs are left unticked; tick one to make another."), holder);
      tables[0] = dataTable(holder, playbooks, {
        id: "auto-playbooks", sort: "file", noun: "playbook", search: "Find playbooks", rowKey: (row) => row.key,
        rowClass: (row) => (row.chosen ? "" : "auto-off"), tools: [allOrNone(playbooks, 0)],
        columns: [
          { key: "make", label: "Make", fixed: true, searched: false, value: (row) => (row.chosen ? 0 : 1),
            render: (row) => rowTick(row, `Make a template of ${row.path}`) },
          { key: "file", label: "File", fixed: true, className: "mono", value: (row) => row.path },
          ...repositoryColumn,
          { key: "plays", label: "Plays", className: "small", value: (row) => row.plays.filter(Boolean),
            render: (row) => row.plays.filter(Boolean).join(" · ") || "Unnamed play" },
          { key: "runby", label: "Already run by", value: (row) => row.runBy.map((item) => item.name), sortValue: (row) => row.runBy.length,
            render: (row) => {
              if (!row.runBy.length) return element("span", "small muted", "No template");
              const cell = element("span", "auto-has");
              cell.append(element("span", "tag", "Has a template"), element("span", "small", row.runBy.map((item) => item.name).join(", ")));
              return cell;
            } },
          { key: "name", label: "Name", fixed: true, value: (row) => row.name, render: (row) => nameBox(row, "Deploy web") },
          { key: "slug", label: "File name", fixed: true, className: "mono", value: (row) => row.slug, render: (row) => slugBox(row, "File name") },
        ],
        filters: [...repositoryFilter,
                  { key: "bare", label: "Not run by a template", kind: "tick", match: (row) => !row.runBy.length },
                  { key: "ticked", label: "Ticked", kind: "tick", match: (row) => row.chosen }],
        empty: "No playbooks found at the top or in playbooks/. Sync the project, or set its layout with Layout.",
        howTo: "projects/auto-interpret", noMatch: "No playbook matches these filters.",
      });
    } else {
      tables[0].draw(playbooks);
    }
  }

  function drawInventories() {
    const [, part] = parts;
    if (!tables[1]) {
      const holder = element("div");
      part.append(element("p", "small muted", canMakeInventories
        ? "Each ticked file becomes an inventory of its own that reads it from the project, kept up to date by each sync. "
          + "Files an inventory already reads are left unticked."
        : "You may not make inventories in this organization, so none is ticked; templates can still run on those there are."), holder);
      tables[1] = dataTable(holder, inventories, {
        id: "auto-inventories", sort: "file", noun: "inventory file", search: "Find inventory files", rowKey: (row) => row.key,
        rowClass: (row) => (row.chosen ? "" : "auto-off"), tools: canMakeInventories ? [allOrNone(inventories, 1)] : [],
        columns: [
          ...(canMakeInventories ? [{ key: "make", label: "Make", fixed: true, searched: false, value: (row) => (row.chosen ? 0 : 1),
                                      render: (row) => rowTick(row, `Make an inventory of ${row.path}`) }] : []),
          { key: "file", label: "File", fixed: true, className: "mono", value: (row) => row.path },
          ...repositoryColumn,
          { key: "readby", label: "Already read by", value: (row) => row.readBy.map((item) => item.name), sortValue: (row) => row.readBy.length,
            render: (row) => {
              if (!row.readBy.length) return element("span", "small muted", "No inventory");
              const cell = element("span", "auto-has");
              cell.append(element("span", "tag", "Has an inventory"), element("span", "small", row.readBy.map((item) => item.name).join(", ")));
              return cell;
            } },
          ...(canMakeInventories ? [
            { key: "name", label: "Name", fixed: true, value: (row) => row.name, render: (row) => nameBox(row, "Production") },
            { key: "slug", label: "Folder name", fixed: true, className: "mono", value: (row) => row.slug, render: (row) => slugBox(row, "Folder name") },
          ] : []),
        ],
        filters: [...repositoryFilter,
                  { key: "bare", label: "Not read by an inventory", kind: "tick", match: (row) => !row.readBy.length }],
        empty: "No inventory files found in this project: INI files, files named hosts or inventory, files in an inventory folder, or YAML starting with all: or plugin:.",
        howTo: "projects/auto-interpret", noMatch: "No inventory file matches these filters.",
      });
    } else {
      tables[1].draw(inventories);
    }
  }

  // The inventories a template may run on: those to be made (by row key), then those there are.
  // Each that reads a file of this project is a candidate for the default.
  function hostChoices() {
    const made = inventories.filter((row) => row.chosen).map((row) => ({
      value: `new:${row.key}`, text: `${row.name.trim() || row.slug} (new)`, repository: row.repository, path: row.path, slug: row.slug }));
    const there = existing.map((inventory) => {
      const source = (inventory.sources ?? []).find((item) => item.kind === "project" && item.project === project.slug);
      return { value: `old:${inventory.slug}`, text: inventory.name, slug: inventory.slug,
               repository: source ? source.repository || first : "", path: source?.path ?? "", reads: Boolean(source) };
    });
    return { all: [...made, ...there], candidates: [...made, ...there.filter((item) => item.reads)] };
  }

  // The inventory a row's template runs on: the person's choice while it is still offered, else
  // the nearest that reads this project's files.
  function hostsValue(row, choices = hostChoices()) {
    if (row.hosts !== null && (row.hosts === "" || choices.all.some((item) => item.value === row.hosts))) return row.hosts;
    return nearestInventory(row, choices.candidates);
  }

  const hostsSlug = (row, choices = hostChoices()) => choices.all.find((item) => item.value === hostsValue(row, choices))?.slug ?? "";

  function hostsCell(row) {
    const choices = hostChoices();
    // A choice no longer offered (a new inventory unticked since) goes back to the default.
    if (row.hosts && !choices.all.some((item) => item.value === row.hosts)) row.hosts = null;
    const box = choice([["", "No inventory"], ...choices.all.map((item) => [item.value, item.text])], hostsValue(row, choices), `Inventory for ${row.name}`);
    const said = element("p", "small");
    const say = () => {
      const count = choices.candidates.length;
      let text = "";
      if (row.hosts !== null) text = box.value ? "" : "It runs on no inventory until one is chosen.";
      else if (!count) text = "No inventory reads this project's files, so none could be chosen: choose one, or it runs on none.";
      else text = count === 1 ? "The one inventory that reads this project's files." : `The nearest of the ${count} that read this project's files.`;
      setText(said, text);
      said.className = `small ${box.value ? "muted" : "auto-none"}`;
      said.hidden = !text;
    };
    box.addEventListener("change", () => { row.hosts = box.value; say(); });
    say();
    const cell = element("div", "auto-hosts");
    cell.append(box, said);
    return cell;
  }

  function surveyCell(row) {
    if (row.variables === null) return marchingAnt("Reading the playbook");
    if (!row.variables.length) return element("span", "small muted", "No variables to ask for");
    const cell = element("div", "auto-asks");
    cell.append(...row.variables.map((name) => {
      const item = tick(name, row.asked.has(name), (on) => { if (on) row.asked.add(name); else row.asked.delete(name); });
      item.classList.add("mono");
      item.title = `Ask for ${name} at launch, as required text`;
      return item;
    }));
    if (row.cut) cell.append(element("span", "small muted", "Only the start of the playbook was read."));
    return cell;
  }

  // Each ticked playbook's variables, read from its text once.
  async function readVariables() {
    const waiting = playbooks.filter((row) => row.chosen && row.variables === null);
    await Promise.all(waiting.map(async (row) => {
      const found = await optional(`api/playbook?project=${encodeURIComponent(project.slug)}&repository=${encodeURIComponent(row.repository)}`
        + `&path=${encodeURIComponent(row.path)}`, null);
      row.variables = found ? undefinedVariables(found.text ?? "") : [];
      row.cut = Boolean(found?.cut);
      row.asked = new Set(row.variables);
    }));
    if (waiting.length && step === 2) tables[2]?.draw(playbooks.filter((row) => row.chosen));
  }

  function drawUses() {
    const [, , part] = parts;
    const chosen = playbooks.filter((row) => row.chosen);
    if (!tables[2]) {
      const holder = element("div");
      part.append(element("p", "small muted", "Which inventory each template runs on, and what its survey asks for at launch. "
                          + "The variables are those its playbook uses in {{ }} but does not set itself; untick any that group_vars, roles or the inventory already give."), holder);
      tables[2] = dataTable(holder, chosen, {
        id: "auto-uses", sort: "name", noun: "template", search: "Find templates", rowKey: (row) => row.key,
        columns: [
          { key: "name", label: "Template", fixed: true, value: (row) => row.name, render: (row) => {
            const cell = element("div", "auto-name");
            cell.append(element("span", "", row.name), element("span", "small muted mono", `${row.slug}.yml`));
            return cell;
          } },
          { key: "file", label: "Playbook", className: "mono small", value: (row) => row.path },
          { key: "hosts", label: "Inventory", fixed: true, value: (row) => hostsSlug(row), render: hostsCell },
          { key: "survey", label: "Survey asks for", fixed: true, value: (row) => row.variables ?? [], render: surveyCell },
        ],
        empty: "No playbook is ticked, so no template will be made. Go back to Playbooks to tick some.",
        howTo: "projects/auto-interpret", noMatch: "No template matches.",
      });
    } else {
      tables[2].draw(chosen);
    }
    readVariables().catch(() => {});
  }

  // How many things will be made, beside the actions.
  const count = element("p", "small muted auto-count");
  count.setAttribute("role", "status");
  function updateCount() {
    const templatesMade = playbooks.filter((row) => row.chosen).length;
    const inventoriesMade = inventories.filter((row) => row.chosen).length;
    setText(count, templatesMade || inventoriesMade
      ? `${plural(templatesMade, "template")} and ${plural(inventoriesMade, "inventory", "inventories")} will be made.`
      : "Nothing is ticked, so nothing will be made.");
  }

  function drawSteps() {
    steps.replaceChildren(...STEPS.map((title, index) => {
      const item = element("li");
      const button = element("button", "wizard-step", `${index + 1}. ${title}`);
      button.type = "button";
      button.title = `Go to step ${index + 1}: ${title}`;
      button.setAttribute("aria-current", String(index === step));
      button.addEventListener("click", () => { step = index; draw(); });
      item.append(button);
      return item;
    }));
    back.disabled = step === 0;
    next.hidden = step === STEPS.length - 1;
    save.className = step === STEPS.length - 1 ? "button-primary" : "button";
  }

  function draw() {
    note.hidden = true;
    drawSteps();
    [drawPlaybooks, drawInventories, drawUses][step]();
    body.replaceChildren(parts[step], count);
    updateCount();
  }

  // The first problem in the ticked rows, as [step, sentence], with each row's said at the row.
  function problem() {
    const found = [
      clashes(playbooks, { names: projectNames, files: projectFiles, kind: "template" }),
      clashes(inventories, { names: inventoryNameList, files: inventoryFolders, kind: "inventory" })];
    playbooks.forEach((row) => { row.problem = found[0].get(row.key) ?? ""; });
    inventories.forEach((row) => { row.problem = found[1].get(row.key) ?? ""; });
    const which = found.findIndex((map) => map.size);
    if (which >= 0) return [which, `${plural(found[which].size, "ticked row needs", "ticked rows need")} a change: each says why under its name.`, true];
    if (!playbooks.some((row) => row.chosen) && !inventories.some((row) => row.chosen)) return [0, "Tick a playbook or an inventory file: nothing would be made.", false];
    return null;
  }

  function refuse(found) {
    note.classList.add("failed");
    step = found[0];
    draw();
    note.hidden = false;
    setText(note, found[1]);
    body.querySelector(".auto-problem:not([hidden])")?.closest("tr")?.querySelector("input.field")?.focus();
  }

  // ``direct`` saves at once when nothing stands in the way (Save); without it the change is
  // shown first (Review the change).
  async function finish(direct) {
    const found = problem();
    if (found) {
      refuse(found);
      return;
    }
    save.disabled = look.disabled = true;
    note.hidden = false;
    note.classList.remove("failed");
    setText(note, direct ? "Saving…" : "Checking…");
    try {
      // The survey needs each playbook read; a template saved before that would ask for nothing.
      await readVariables().catch(() => {});
      const choices = hostChoices();
      const wanted = filesToWrite({ organization, project, playbooks, inventories, hostsOf: (row) => hostsSlug(row, choices) });
      await reviewFiles(container, organization, {
        wanted, focus: wanted.keys().next().value, direct, back: show,
        done: (saved) => done(saved), textAddress: `config.html${inOrganization("", organization)}`,
      });
    } catch (error) {
      // Whatever went wrong is said here, rather than the buttons seeming to do nothing.
      note.hidden = false;
      note.classList.add("failed");
      setText(note, `It could not be saved: ${error?.message ?? error}. Nothing was written.`);
      console.error(error);
    } finally {
      save.disabled = look.disabled = false;
    }
  }

  back.addEventListener("click", () => { step -= 1; draw(); });
  next.addEventListener("click", () => {
    // A step's own clashes are said before going on.
    const found = problem();
    if (found?.[2] && found[0] === step) {
      refuse(found);
      return;
    }
    step += 1;
    draw();
  });
  save.addEventListener("click", () => finish(true));
  look.addEventListener("click", () => finish(false));
  quit.addEventListener("click", () => done(false));
  show();
}
