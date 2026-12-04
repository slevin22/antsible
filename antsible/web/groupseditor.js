// Grouping an inventory's hosts and setting their variables in the GUI, in three tabs: Hosts
// (tick hosts into groups, add hosts by hand), Pattern groups (every host whose name matches a
// glob or a regex) and Rules (if/then rows, or rules.yml as text). The first is kept in the
// inventory's own groups.yml, the other two in its rules.yml (see inventoryrules.js); Save
// writes both, and adds them to the inventory's sources if they are not there, in one change.

// =============================================================================
// Imports
// =============================================================================

import { dataTable }                          from "./datatable.js";
import { element, setText }                   from "./dom.js";
import { keepHeading, openEditor }            from "./editor.js";
import { readFile, reviewFiles }              from "./filereview.js";
import { backBar, choice, input, suggest }    from "./forms.js";
import { matchesVariable }                    from "./hosttable.js";
import { inventoryYaml, newSource }           from "./inventoryform.js";
import { HOST_NAME, NAME, NO_VALUE, OPERATORS, patternProblem, patternTester, readHostLines, readRules,
         readStatic, ruleApplies, ruleProblem, rulesYaml, staticYaml } from "./inventoryrules.js";
import { inOrganization }                     from "./orgs.js";
import { fetchJson }                          from "./session.js";
import { plural }                             from "./format.js";


// =============================================================================
// Constants
// =============================================================================

const TABS = [["hosts", "Hosts"], ["patterns", "Pattern groups"], ["rules", "Rules"]];
// Up to this many matching hosts are named in a preview.
const NAMED = 8;


// =============================================================================
// Helpers
// =============================================================================

const button = (text, title = "") => {
  const made = element("button", "button", text);
  made.type = "button";
  if (title) made.title = title;
  return made;
};

const preview = (names) => (names.length ? `Matches ${plural(names.length, "host")} now: ${names.slice(0, NAMED).join(", ")}${names.length > NAMED ? "…" : ""}`
  : "Matches no host now.");

// A name for a new source that no other source has.
function freeName(base, sources) {
  let name = base;
  for (let count = 2; sources.some((source) => source.name === name); count += 1) name = `${base} ${count}`;
  return name;
}


// =============================================================================
// Core logic
// =============================================================================

// ``inventory`` is its view with hosts (api/inventory); ``done(saved, slug)`` follows.
export async function openGroupsEditor(container, organization, inventory, done, tab = "hosts") {
  const files = await fetchJson(inOrganization(`api/inventory/groups?slug=${encodeURIComponent(inventory.slug)}`, organization));
  if (!files.static.readable) {
    container.replaceChildren(element("p", "failed", `${files.static.path.split("/").pop()} could not be read as YAML. Fix it as text first (Edit file beside its source).`));
    return;
  }
  const own = readStatic(files.static.hosts);
  let rulesText = files.rules.text;
  const read = readRules(rulesText);
  const model = read ?? { patterns: [], rules: [] };
  // Text that is not in the builder's shapes stays text.
  let asText = !read;
  const chosen = new Set();
  let current = tab;
  // Every host to match and choose from: as last read, and any added here not read yet.
  const known = () => [...inventory.hosts.map((host) => ({ name: host.name, groups: host.groups, vars: host.vars })),
                       ...own.hosts.filter((host) => !inventory.hosts.some((item) => item.name === host.name))
                         .map((host) => ({ name: host.name, groups: own.groups.filter((group) => group.hosts.includes(host.name)).map((group) => group.name),
                                           vars: host.vars, added: true }))];
  const variables = () => [...new Set([HOST_NAME, ...known().flatMap((host) => Object.keys(host.vars ?? {}))])].sort();

  const tabs = element("div", "group");
  tabs.setAttribute("role", "tablist");
  const body = element("div", "groups-body");
  const note = element("p", "small failed");
  note.hidden = true;
  const save = element("button", "button-primary", "Save");
  const look = button("Review the change", "See each file's change before saving");
  const quit = button("Cancel");
  save.type = "button";
  const actions = element("div", "form-actions");
  actions.append(save, look, quit);
  container.replaceChildren(backBar(() => done(false), "Leave without saving", `‹ ${inventory.name}`),
                            element("p", "small muted", `Kept in ${files.static.path.split("/").pop()} and ${files.rules.path.split("/").pop()} in the inventory's folder, Ansible's own files; saving adds them to its sources.`),
                            tabs, body, note, actions);

  function drawTabs() {
    tabs.replaceChildren(...TABS.map(([key, text]) => {
      const item = button(text);
      item.setAttribute("role", "tab");
      item.setAttribute("aria-selected", String(key === current));
      item.addEventListener("click", () => { current = key; drawTabs(); draw(); });
      return item;
    }));
  }

  function draw() {
    note.hidden = true;
    // The text editor has its own buttons (its Review the change saves everything).
    actions.hidden = current === "rules" && asText;
    if (current === "hosts") drawHosts();
    else if (current === "patterns") drawPatterns();
    else drawRules();
  }

  // -- Hosts ---------------------------------------------------------------

  function drawHosts() {
    const holder = element("div", "groups-table");
    const count = element("span", "small muted");
    const sayCount = () => setText(count, `${chosen.size} chosen`);
    const all = button("Select all shown", "Tick every host the search and filters leave");
    const none = button("Select none");
    const addTo = button("Add to group…", "Put the ticked hosts in a group of this inventory's own");
    const bar = element("div", "add-many");
    bar.append(all, none, count, addTo);
    const rows = known();
    const table = dataTable(holder, rows, {
      id: "groups-hosts", search: "Find hosts, groups or values", sort: "name", noun: "host", rowKey: (row) => row.name,
      columns: [
        { key: "tick", label: "Chosen", fixed: true, searched: false, value: (row) => (chosen.has(row.name) ? 1 : 0),
          render: (row) => {
            const box = element("input");
            box.type = "checkbox";
            box.checked = chosen.has(row.name);
            box.setAttribute("aria-label", `Choose ${row.name}`);
            box.addEventListener("change", () => { if (box.checked) chosen.add(row.name); else chosen.delete(row.name); sayCount(); });
            return box;
          } },
        { key: "name", label: "Host", fixed: true, className: "mono", value: (row) => row.name,
          render: (row) => (row.added ? `${row.name} (added here, not read yet)` : row.name) },
        { key: "groups", label: "Groups", className: "small", value: (row) => row.groups },
        { key: "vars", label: "Variables", className: "small muted", value: (row) => Object.entries(row.vars ?? {}).map(([key, value]) => `${key}=${typeof value === "object" ? JSON.stringify(value) : value}`),
          render: (row) => Object.keys(row.vars ?? {}).filter((key) => !key.startsWith("ansible_")).slice(0, 4).join(", ") },
      ],
      filters: [
        { key: "group", label: "Group", options: (found) => [...new Set(found.flatMap((row) => row.groups))].sort().map((name) => [name, name]),
          match: (row, value) => row.groups.includes(value) },
        { key: "variable", label: "Variable, or name=value", kind: "text", match: (row, value) => matchesVariable(row.vars ?? {}, value) },
      ],
      empty: "No hosts yet: read the inventory, or add hosts below.", noMatch: "No host matches these filters.",
    });
    sayCount();
    all.addEventListener("click", () => { for (const row of table.shown()) chosen.add(row.name); table.draw(rows); sayCount(); });
    none.addEventListener("click", () => { chosen.clear(); table.draw(rows); sayCount(); });
    addTo.addEventListener("click", () => {
      if (!chosen.size) {
        say("Tick the hosts to put in a group first.");
        return;
      }
      const name = input("", "group name", { label: "Group" });
      const list = suggest(name, own.groups.map((group) => group.name), "groups-own");
      const go = button(`Add ${plural(chosen.size, "host")}`);
      const part = element("div", "add-many");
      part.append(element("span", "small", "To the group (new, or one of this inventory's own):"), name, list, go);
      bar.after(part);
      name.focus();
      go.addEventListener("click", () => {
        const group = name.value.trim();
        if (!NAME.test(group)) {
          say("Name the group with letters, digits and _, starting with a letter.");
          return;
        }
        let found = own.groups.find((item) => item.name === group);
        if (!found) {
          found = { name: group, hosts: [], children: [], vars: {} };
          own.groups.push(found);
        }
        for (const host of chosen) {
          if (!found.hosts.includes(host)) found.hosts.push(host);
          if (!own.hosts.some((item) => item.name === host)) own.hosts.push({ name: host, vars: {} });
        }
        chosen.clear();
        draw();
      });
    });

    // What this inventory's own file holds: its groups, then the hosts in it.
    const groups = element("div", "edit-groups");
    groups.append(...own.groups.map((group) => {
      const line = element("div", "chips");
      const remove = button("Remove", `Take the group ${group.name} out of this file`);
      remove.addEventListener("click", () => { own.groups.splice(own.groups.indexOf(group), 1); draw(); });
      line.append(element("strong", "mono", group.name), ...group.hosts.map((host) => {
        const chip = element("span", "chip", `${host} `);
        const out = element("button", "chip", "×");
        out.type = "button";
        out.title = `Take ${host} out of ${group.name}`;
        out.setAttribute("aria-label", out.title);
        out.addEventListener("click", () => { group.hosts.splice(group.hosts.indexOf(host), 1); draw(); });
        chip.append(out);
        return chip;
      }), ...(group.children.length ? [element("span", "small muted", `and groups ${group.children.join(", ")}`)] : []), remove);
      return line;
    }));
    const hosts = element("div", "edit-groups");
    hosts.append(...own.hosts.map((host) => {
      const line = element("div", "chips");
      const remove = button("Remove", `Take ${host.name} out of this file, and out of its groups here`);
      remove.addEventListener("click", () => {
        own.hosts.splice(own.hosts.indexOf(host), 1);
        for (const group of own.groups) group.hosts = group.hosts.filter((name) => name !== host.name);
        draw();
      });
      const vars = Object.entries(host.vars).map(([key, value]) => `${key}=${typeof value === "object" ? JSON.stringify(value) : value}`).join(" ");
      line.append(element("span", "mono", host.name), element("span", "small muted", vars), remove);
      return line;
    }));
    const lines = element("textarea", "field");
    lines.rows = 4;
    lines.placeholder = "One host per line, with any variables after it:\nweb9 ansible_host=10.0.0.9 tier=front";
    lines.setAttribute("aria-label", "Hosts to add");
    const add = button("Add them");
    add.addEventListener("click", () => {
      const found = readHostLines(lines.value);
      if (found.problem) {
        say(found.problem);
        return;
      }
      for (const host of found.hosts) {
        const there = own.hosts.find((item) => item.name === host.name);
        if (there) Object.assign(there.vars, host.vars);
        else own.hosts.push(host);
      }
      draw();
    });
    const adding = element("div", "add-many");
    adding.append(lines, add);
    body.replaceChildren(bar, holder,
                         element("h3", "section-title", "Groups of chosen hosts"),
                         own.groups.length ? groups : element("p", "small muted", "None yet. Tick hosts above, then Add to group…"),
                         element("h3", "section-title", "Add hosts"), adding,
                         element("h3", "section-title", `In ${files.static.path.split("/").pop()}`),
                         own.hosts.length ? hosts : element("p", "small muted", "No hosts yet."));
  }

  // -- Pattern groups ------------------------------------------------------

  function drawPatterns() {
    if (asText) {
      const open = button("Open the text");
      open.addEventListener("click", () => { current = "rules"; drawTabs(); draw(); });
      body.replaceChildren(element("p", "small muted", "The pattern groups are in the rules, which are being edited as text."), open);
      return;
    }
    const list = element("div", "edit-groups");
    const names = known().map((host) => host.name);
    list.append(...model.patterns.map((row, index) => {
      const line = element("div", "rule-row");
      const group = input(row.group, "webservers", { label: "Group" });
      const kind = choice([["glob", "Glob"], ["regex", "Regex"]], row.kind, "Kind of pattern");
      const pattern = input(row.pattern, row.kind === "glob" ? "web*" : "^web\\d+", { label: "Pattern" });
      const shown = element("span", "small muted");
      const show = () => {
        const test = row.pattern ? patternTester(row) : null;
        setText(shown, !row.pattern ? "" : test ? preview(names.filter(test)) : "This regex cannot be read.");
        shown.className = `small ${row.pattern && !test ? "failed" : "muted"}`;
      };
      group.addEventListener("input", () => { row.group = group.value.trim(); });
      kind.addEventListener("change", () => { row.kind = kind.value; show(); });
      pattern.addEventListener("input", () => { row.pattern = pattern.value.trim(); show(); });
      const remove = button("Remove");
      remove.addEventListener("click", () => { model.patterns.splice(index, 1); draw(); });
      line.append(element("span", "small", "Group"), group, kind, pattern, remove, shown);
      show();
      return line;
    }));
    const add = button("Add a pattern group");
    add.addEventListener("click", () => {
      model.patterns.push({ group: "", kind: "glob", pattern: "" });
      draw();
      list.lastElementChild?.querySelector("input")?.focus();
    });
    body.replaceChildren(element("p", "small muted", "Every host whose name matches is in the group. A glob such as web* or db-[0-9]? matches the whole name; a regex matches from the start of the name."),
                         list, add, ...textSwitch());
  }

  // -- Rules -----------------------------------------------------------------

  function ruleRow(rule, index) {
    const line = element("div", "rule-row");
    const asHost = rule.subject === HOST_NAME;
    const subject = choice([["host", "Host name"], ["variable", "Variable"]], asHost ? "host" : "variable", "What it looks at");
    const name = input(asHost ? "" : rule.subject, "env", { label: "Variable", list: "groups-variables" });
    name.hidden = asHost;
    const op = choice(OPERATORS, rule.op, "How it compares");
    const value = input(rule.value, "prod", { label: "Value" });
    value.hidden = NO_VALUE.has(rule.op);
    const action = choice([["set", "set variable"], ["group", "add to group"]], rule.action, "What it does");
    const target = input(rule.target, rule.action === "group" ? "production" : "tier", { label: rule.action === "group" ? "Group" : "Variable" });
    const to = input(rule.to, "gold", { label: "To" });
    const toWord = element("span", "small", "to");
    to.hidden = toWord.hidden = rule.action !== "set";
    const shown = element("span", "small muted");
    const show = () => {
      if (!NAME.test(rule.subject)) return setText(shown, "");
      return setText(shown, preview(known().filter((host) => ruleApplies(rule, host)).map((host) => host.name)));
    };
    subject.addEventListener("change", () => { rule.subject = subject.value === "host" ? HOST_NAME : name.value.trim(); name.hidden = subject.value === "host"; show(); });
    name.addEventListener("input", () => { rule.subject = name.value.trim(); show(); });
    op.addEventListener("change", () => { rule.op = op.value; value.hidden = NO_VALUE.has(rule.op); show(); });
    value.addEventListener("input", () => { rule.value = value.value; show(); });
    action.addEventListener("change", () => { rule.action = action.value; to.hidden = toWord.hidden = rule.action !== "set"; });
    target.addEventListener("input", () => { rule.target = target.value.trim(); });
    to.addEventListener("input", () => { rule.to = to.value; });
    const remove = button("Remove");
    remove.addEventListener("click", () => { model.rules.splice(index, 1); draw(); });
    line.append(element("span", "small", "If"), subject, name, op, value, element("span", "small", "then"), action, target, toWord, to, remove, shown);
    show();
    return line;
  }

  function drawRules() {
    if (asText) {
      openText();
      return;
    }
    const list = element("div", "edit-groups");
    list.append(...model.rules.map(ruleRow));
    const names = element("datalist");
    names.id = "groups-variables";
    names.append(...variables().filter((name) => name !== HOST_NAME).map((name) => Object.assign(element("option"), { value: name })));
    const add = button("Add a rule");
    add.addEventListener("click", () => {
      model.rules.push({ subject: "", op: "equals", value: "", action: "set", target: "", to: "" });
      draw();
    });
    body.replaceChildren(element("p", "small muted", "When several rules set one variable, the lowest one that applies wins; a host no rule applies to keeps its value. Rules add groups and variables; to leave hosts out, make another inventory from this one with a host pattern under Matching (all:!retired, say)."),
                         names, list, add, ...textSwitch());
  }

  // Edit as text: rules.yml in the code editor, checked with the other files saved with it.
  function textSwitch() {
    const text = button("Edit as text", `${files.rules.path.split("/").pop()} in the code editor: Jinja expressions on an allowlist`);
    text.addEventListener("click", () => {
      const found = builderProblem();
      if (found) {
        say(found);
        return;
      }
      rulesText = rulesYaml(model);
      asText = true;
      current = "rules";
      drawTabs();
      draw();
    });
    return [element("p", "small"), text];
  }

  async function openText() {
    note.hidden = true;
    // The other files as they would be saved with it, for its check: they cannot change while
    // the text is open.
    const others = await wanted(false);
    openEditor(body, organization, { path: files.rules.path, text: files.rules.text, base: "" }, () => done(false), rulesText,
      (form) => {
        Object.assign(model, form);
        asText = false;
        draw();
      }, { within: {
        back: "Back to the builder",
        files: () => others,
        shapes: (text) => readRules(text),
        text: (text) => { rulesText = text; },
        save: () => review(false),
      } });
  }

  // -- Saving ----------------------------------------------------------------

  function say(text) {
    note.hidden = false;
    setText(note, text);
  }

  function builderProblem() {
    if (asText) return "";
    for (const [index, row] of model.patterns.entries()) {
      const found = patternProblem(row, index);
      if (found) return found;
    }
    for (const [index, rule] of model.rules.entries()) {
      const found = ruleProblem(rule, index);
      if (found) return found;
    }
    return "";
  }

  const staticUsed = () => Boolean(files.static.source || own.hosts.length || own.groups.length);
  const rulesWritten = () => (asText ? rulesText : rulesYaml(model));
  const rulesUsed = () => Boolean(files.rules.source || (asText ? rulesText.trim() : model.patterns.length + model.rules.length));

  // The files saved together, as {path, text}, other than rules.yml when ``withRules`` is false
  // (the editor checks that one itself); inventory.yml only when a source must be added.
  async function wanted(withRules = true) {
    const found = [];
    if (staticUsed()) found.push({ path: files.static.path, text: staticYaml(own) });
    if (withRules && rulesUsed()) found.push({ path: files.rules.path, text: rulesWritten() });
    const sources = [...inventory.sources];
    const relative = (path) => path.slice(inventory.folder.length + 1);
    if (staticUsed() && !files.static.source) {
      const added = { ...newSource("files"), name: freeName("Groups", sources), files: relative(files.static.path) };
      // Before any rules, which work on it too.
      const rules = sources.findIndex((source) => source.kind === "rules");
      sources.splice(rules === -1 ? sources.length : rules, 0, added);
    }
    if (rulesUsed() && !files.rules.source) {
      sources.push({ ...newSource("rules"), name: freeName("Rules", sources), rules: relative(files.rules.path) });
    }
    if (sources.length !== inventory.sources.length) {
      const now = await readFile(organization, inventory.file);
      found.push({ path: inventory.file, text: keepHeading(now?.text ?? "", inventoryYaml({ ...inventory, sources })) });
    }
    return found;
  }

  async function review(direct) {
    const found = builderProblem();
    if (found) {
      say(found);
      return;
    }
    const changes = await wanted();
    if (!changes.length) {
      done(false);
      return;
    }
    // Back from the review is the form as it was, unsaved changes and all.
    const form = [...container.childNodes];
    await reviewFiles(container, organization, {
      wanted: new Map(changes.map((file) => [file.path, file.text])), focus: changes[0].path, direct,
      done: (saved) => done(saved, inventory.slug, readAfter()),
      back: () => container.replaceChildren(...form),
      textAddress: `config.html${inOrganization("", organization)}#${encodeURIComponent(changes[0].path)}`,
    });
  }

  // Which source to read after saving: the groups file (the rules are read after it), or just
  // the rules when only they changed.
  function readAfter() {
    const changed = staticYaml(own) !== staticYaml(readStatic(files.static.hosts));
    const sources = inventory.sources;
    if (staticUsed() && (changed || !files.static.source)) return files.static.source || freeName("Groups", sources);
    return files.rules.source || freeName("Rules", sources);
  }

  save.addEventListener("click", () => review(true));
  look.addEventListener("click", () => review(false));
  quit.addEventListener("click", () => done(false));
  drawTabs();
  draw();
}
