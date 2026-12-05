// The Launch page's list: templates and workflows by project and group, as folders (groups are
// folders on disk). Dragging moves a thing into a group; with Ctrl or Alt it links it there too.
// The same things are also a table (the page's second view), for comparing them.

// =============================================================================
// Imports
// =============================================================================

import { matcher } from "./search.js";
import { dataTable }                from "./datatable.js";
import { cloneMany }                from "./clone.js";
import { confirmAction }            from "./confirm.js";
import { element, linkTo }          from "./dom.js";
import { colourLines, lineDiff }    from "./editor.js";
import { readFile }                 from "./filereview.js";
import { plural, timeNode }         from "./format.js";
import { outcomeOf }                from "./homeview.js";
import { listRow }                  from "./listrow.js";
import { bulkOutcome, removeMany }  from "./removal.js";
import { inOrganization }            from "./orgs.js";
import { fetchJson, send }          from "./session.js";
import { statusShape, workflowShape } from "./shapes.js";
import { drawTree, treeOf }         from "./tree.js";


// =============================================================================
// Constants
// =============================================================================

const CLOSED_STORAGE = "antsible-launch-closed";

// The settings a bulk change may make, as the server takes them. ``kind``: a ``list`` has items
// added and taken away (``pick`` names where a choice of them comes from; none: typed), the
// rest are set to one value or cleared (back to the default): a ``count`` is a whole number from
// ``min`` to ``max`` (``none`` also allows the word), a ``flag`` is yes or no, a ``choice`` is
// one of ``options``, ``text`` is typed. ``label`` is how a sentence names it.
export const SETTINGS = [
  { key: "credentials", name: "Credentials", label: "credentials", kind: "list", pick: "credentials" },
  { key: "inventories", name: "Inventories", label: "inventories", kind: "list", pick: "inventories" },
  { key: "tags", name: "Tags", label: "tags", kind: "list" },
  { key: "skip_tags", name: "Skipped tags", label: "skipped tags", kind: "list" },
  { key: "ask", name: "Asked at launch", label: "launch questions", kind: "list", pick: "ask" },
  { key: "forks", name: "Forks", label: "forks", kind: "count", min: 1, max: 500 },
  { key: "verbosity", name: "Verbosity", label: "verbosity", kind: "count", min: 0, max: 4 },
  { key: "time_limit", name: "Time limit (minutes)", label: "time limit", kind: "count", min: 1, max: 10080, none: true },
  { key: "check", name: "Check mode", label: "check mode", kind: "flag" },
  { key: "diff", name: "Diff", label: "diff", kind: "flag" },
  { key: "become", name: "Become (sudo)", label: "become", kind: "flag" },
  { key: "strategy", name: "Strategy", label: "strategy", kind: "choice", options: ["linear", "free", "host_pinned"] },
  { key: "inventory", name: "Inventory file", label: "inventory file", kind: "text" },
];

// What a template may ask at launch (ASKABLE in the server's config kinds).
const ASKABLE = [["limit", "Limit"], ["tags", "Tags"], ["skip_tags", "Skipped tags"], ["check", "Check mode"], ["diff", "Diff"],
                 ["verbosity", "Verbosity"], ["vars", "Extra variables"], ["inventories", "Inventories"], ["credentials", "Credentials"]];


// =============================================================================
// Helpers
// =============================================================================

// Workflows are marked ``w:`` in the address, since a template and a workflow may share a name.
export function keyOf(item) {
  return `${item.kind === "workflow" ? "w:" : ""}${item.project}/${item.slug}`;
}

export const isWorkflow = (item) => item?.kind === "workflow";

// Whether a template or workflow matches what was searched for (search.js rules).
export function matches(template, text, { regex = false } = {}) {
  const test = matcher(text, { regex });
  return test.empty || test([template.name, template.description, template.project_name, template.playbook,
                             ...template.group].join(" "));
}

const kindFolder = (item) => (item.kind === "workflow" ? "workflows" : "templates");
const homeOf     = (item) => item.file.replace(/\/(template|workflow)\.yml$/, "");

function groupsFolder(organization, project, kind, groups) {
  return [`orgs/${organization}/projects/${project}/${kind}`, ...groups].join("/");
}

// Where a thing's file (or .d folder, or a link to it) sits, for moving it.
function placeOf(organization, item) {
  if (!item.linkedIn) return homeOf(item);
  return [groupsFolder(organization, item.project, kindFolder(item), item.linkedIn), homeOf(item).split("/").pop()].join("/");
}

function templateRow(template, searching) {
  const where = searching && template.group.length ? `${template.group.join(" / ")} · ` : "";
  const what  = isWorkflow(template) ? `Workflow · ${template.steps.length} steps` : template.playbook;
  const row = listRow({
    href: `#${keyOf(template)}`, data: { key: keyOf(template) }, name: template.name,
    detail: `${where}${what}`, title: template.description || template.name,
    mark: isWorkflow(template) ? workflowShape() : statusShape(template.can_launch ? "ok" : null),
  });
  if (template.linkedIn) row.classList.add("linked");
  return row;
}


// =============================================================================
// Core logic
// =============================================================================

// Each project's groups, from where its templates and workflows sit and the groups made here.
export function groupsByProject(templates, madeGroups) {
  const found = new Map();
  const note = (project, groups) => {
    for (let depth = 1; depth <= groups.length; depth += 1) {
      const list = found.get(project) ?? found.set(project, []).get(project);
      const path = groups.slice(0, depth);
      if (!list.some((item) => item.join("/") === path.join("/"))) list.push(path);
    }
  };
  for (const item of templates) {
    note(item.project, item.group ?? []);
    for (const also of item.also_in ?? []) note(item.project, also);
  }
  for (const extra of madeGroups) note(extra.project, extra.groups);
  for (const list of found.values()) list.sort((a, b) => a.join("/").localeCompare(b.join("/")));
  return found;
}

// The tree's nodes for ``found``. ``problem(text)`` says why a move failed.
export function templateTree(found, { organization, madeGroups, searching, problem, removeGroup = null }) {
  const projectOf = new Map(found.map((item) => [item.project_name, item.project]));
  for (const extra of madeGroups) projectOf.set(extra.project_name, extra.project);
  const root = treeOf(found, (template) => [
    [[template.project_name, ...template.group], template],
    ...(template.also_in ?? []).map((groups) => [[template.project_name, ...groups], { ...template, linkedIn: groups }]),
  ], {
    folderData: (path) => ({ project: projectOf.get(path[0]), groups: path.slice(1) }),
    empty: madeGroups.map((extra) => [extra.project_name, ...extra.groups]),
  });

  let dragged = null;
  async function change(action, folder, linking) {
    const item = dragged;
    const to   = groupsFolder(organization, folder.project, kindFolder(item), folder.groups);
    const from = linking ? homeOf(item) : placeOf(organization, item);
    const reply = await send(`api/config/${action}`, { org: organization, from, to });
    if (reply.ok) location.reload();
    else problem(reply.body.error ?? `It could not be ${action === "link" ? "linked" : "moved"}.`);
  }
  const removing = (folder) => {
    if (!removeGroup || !folder.groups.length) return null;
    const button = element("button", "link-button-plain", "Remove this group");
    button.type  = "button";
    button.title = `Remove the empty ${folder.groups.join(" / ")} group (its folder)`;
    button.addEventListener("click", () => removeGroup(folder));
    return button;
  };
  return drawTree(root, (template) => templateRow(template, searching), {
    storage: CLOSED_STORAGE, searching, emptyText: "Drag templates or workflows here.", empty: removing,
    drag: {
      start: (item) => { dragged = item; },
      end: () => { dragged = null; },
      accepts: (folder) => Boolean(dragged) && dragged.project === folder.project,
      drop: (folder, event) => (event.ctrlKey || event.altKey ? change("link", folder, true) : change("move", folder, false)),
    },
  });
}

// The groups a thing is in, its own first; those it is linked into can be left.
export function groupsFact(facts, item, organization, problem) {
  const others = item.also_in ?? [];
  if (!others.length) return;
  const holder = element("dd", "chips");
  holder.append(element("span", "chip", item.group.length ? item.group.join(" / ") : "No group"));
  for (const groups of others) {
    const chip = element("span", "chip");
    chip.append(groups.join(" / "));
    if (item.can_edit !== false) {
      const leave = element("button", "chip-remove", "×");
      leave.type = "button";
      leave.title = `Take it out of ${groups.join(" / ")}; it stays in its other groups`;
      leave.setAttribute("aria-label", leave.title);
      leave.addEventListener("click", async () => {
        const path  = [groupsFolder(organization, item.project, kindFolder(item), groups), homeOf(item).split("/").pop()].join("/");
        const reply = await send("api/config/unlink", { org: organization, path });
        if (reply.ok) location.reload();
        else problem(reply.body.error ?? "It could not be taken out.");
      });
      chip.append(leave);
    }
    holder.append(chip);
  }
  facts.append(element("dt", "", "Groups"), holder);
}


// A group's name as typed: parts of letters, digits, spaces and - _ . @ + joined with /.
const GROUP_PART = /^[A-Za-z0-9_@+ -][A-Za-z0-9_.@+ -]{0,59}$/;

// Things named in a confirmation: each with its kind, project and group.
function itemList(rows) {
  const list = element("ul", "small removal-list");
  list.append(...rows.slice(0, 20).map((item) => element("li", "",
    `${item.name} · ${isWorkflow(item) ? "workflow" : "template"} · ${item.project_name}${item.group.length ? ` · ${item.group.join(" / ")}` : ""}`)));
  if (rows.length > 20) list.append(element("li", "muted", `and ${rows.length - 20} more`));
  return list;
}

// A template the setting change would alter, as a line: "Deploy web · Demo", and the
// workflow it came through, when it was not ticked itself.
export function changeLine({ name, project_name, via = [] }) {
  return `${name} · ${project_name}${via.length ? ` · through ${via.join(", ")}` : ""}`;
}

// The way a setting may be changed: lists have items added or taken away, the rest set or cleared.
export function waysOf(setting) {
  return setting.kind === "list" ? [["add", "Add"], ["remove", "Take away"]] : [["set", "Set to"], ["clear", "Clear (use the default)"]];
}

// What the person chose as the server's request: { key, action, value } (no value to clear), or
// { error } saying what to fix. ``raw`` is the field's text; a flag is "yes" or "no".
export function settingRequest(setting, action, raw = "") {
  const { key, kind } = setting;
  if (action === "clear") return { key, action };
  const text = String(raw).trim();
  if (kind === "flag") return { key, action, value: text === "yes" };
  if (kind === "count") {
    if (setting.none && text.toLowerCase() === "none") return { key, action, value: "none" };
    const number = Number(text);
    if (!/^\d+$/.test(text) || number < setting.min || number > setting.max) {
      return { error: `${setting.name} is a whole number from ${setting.min} to ${setting.max}${setting.none ? ", or none" : ""}.` };
    }
    return { key, action, value: number };
  }
  return text ? { key, action, value: text } : { error: `Give a value for ${setting.label}.` };
}

// A request in words, before it is made (``now``) and when it is done (``done``):
// "Add web to tags" / "Added web to tags".
export function changeWords(setting, { action, value }) {
  const shown = value === true ? "yes" : value === false ? "no" : value;
  const { label } = setting;
  return {
    add:    { now: `Add ${shown} to ${label}`, done: `Added ${shown} to ${label}` },
    remove: { now: `Take ${shown} from ${label}`, done: `Took ${shown} from ${label}` },
    set:    { now: `Set ${label} to ${shown}`, done: `Set ${label} to ${shown}` },
    clear:  { now: `Clear ${label}`, done: `Cleared ${label}` },
  }[action];
}

// What a template that is left as it was says for itself, by what was asked of it.
const SAME = { add: "already had it", remove: "did not have it", set: "already that", clear: "had none" };

// What the server left out, as [count, why] pairs for ``bulkOutcome``: ``skipped`` are the
// ticked rows the person may not change, ``action`` is what was asked (add, remove, set, clear).
export function leftOut(reply, skipped = 0, action = "add") {
  const refused = (reply.refused ?? []).map((item) => `${item.name}: ${item.error}`);
  return [[skipped, "not yours to change"],
          [(reply.unchanged ?? []).length, SAME[action]],
          [refused.length, `refused (${refused.join("; ")})`],
          [(reply.missing ?? []).length, "not found"]];
}

// The bulk actions of the table. ``bulk`` is the page's: { organization, groups() (each
// project's groups, as groupsByProject gives them), credentials() (the organization's credential
// names), report(text) (the status line), reload() (read them again from the server and draw;
// awaited) }. Each acts on the ticked rows the person may change.
function bulkActions(bulk) {
  const { organization, report, reload } = bulk;
  const may = (item) => item.can_edit !== false;

  async function clone(rows, skipped) {
    const { made, refused } = await cloneMany(organization, { items: rows.map((item) => ({ name: item.name, file: item.file })),
                                                              noun: "template or workflow", nouns: "templates and workflows" });
    if (!made.length && !refused) return false;
    if (made.length === 1) {
      // One copy opens, ready to edit, as a saved one does.
      const source = rows.find((item) => item.name === made[0].name);
      const slug   = made[0].file.replace(/\/(?:template|workflow)\.ya?ml$/, "").split("/").pop().replace(/\.ya?ml$/, "");
      history.replaceState(history.state, "", `#${isWorkflow(source) ? "w:" : ""}${source.project}/${slug}`);
      location.reload();
      return true;
    }
    if (made.length) await reload();
    report(refused || bulkOutcome(`Copied ${plural(made.length, "template or workflow", "templates and workflows")}.`, "template",
                                  [[skipped, "not yours to change"]]));
    return Boolean(made.length);
  }

  async function move(rows, skipped) {
    const projects = new Set(rows.map((item) => item.project));
    if (projects.size > 1) {
      report("Those are in different projects. A group belongs to one project: tick things of one project to move them.");
      return false;
    }
    const project = rows[0].project;
    const groups  = bulk.groups().get(project) ?? [];
    const choice  = element("select", "field");
    choice.append(element("option", "", "No group (the top)"), ...groups.map((path) => Object.assign(element("option", "", path.join(" / ")), { value: path.join("/") })));
    choice.firstChild.value = "";
    const typed = element("input", "field");
    typed.placeholder = "Or a new group, such as Web / Staging";
    typed.autocomplete = "off";
    const detail = element("div");
    const pickGroup = element("label", "form-field");
    pickGroup.append(element("span", "name", "Group"), choice);
    const newGroup = element("label", "form-field");
    newGroup.append(element("span", "name", "New group"), typed);
    detail.append(itemList(rows), pickGroup, newGroup, element("p", "small muted", `They move within ${rows[0].project_name}; the group is made if it is new.`));
    if (!await confirmAction(`Move ${plural(rows.length, "thing")} to a group?`, detail, "Move", "Cancel", false)) return false;
    const target = typed.value.trim() ? typed.value.split("/").map((part) => part.trim()).filter(Boolean) : choice.value.split("/").filter(Boolean);
    if (target.length > 7 || target.some((part) => !GROUP_PART.test(part) || part.endsWith(".d"))) {
      report("A group name is letters, digits, spaces and - _ . @ + ; use / to nest.");
      return false;
    }
    const refused = [];
    let moved = 0;
    let already = 0;
    for (const item of rows) {
      if (item.group.join("/") === target.join("/")) {
        already += 1;
        continue;
      }
      const to    = groupsFolder(organization, project, kindFolder(item), target);
      const reply = await send("api/config/move", { org: organization, from: homeOf(item), to });
      if (reply.ok) moved += 1;
      else refused.push(`${item.name}: ${reply.body.error ?? "refused"}`);
    }
    if (moved) await reload();
    report(bulkOutcome(`Moved ${plural(moved, "thing")} to ${target.length ? target.join(" / ") : "the top"}.`, "thing",
                       [[skipped, "not yours to change"], [already, "already there"], [refused.length, `refused (${refused.join("; ")})`]]));
    return true;
  }

  // Only a template that asks for nothing and has no survey: it runs on its own values.
  async function run(rows, skipped) {
    const detail = element("div");
    detail.append(itemList(rows), element("p", "small muted", "Each runs with its own values and starts at once."));
    if (!await confirmAction(`Run ${plural(rows.length, "template")}?`, detail, `Run ${rows.length === 1 ? "it" : "them"}`, "Cancel", false)) return false;
    const refused = [];
    let started = 0;
    for (const item of rows) {
      const reply = await send("api/launch", { org: organization, project: item.project, template: item.slug, values: {}, preset: "", answers: {} });
      if (reply.ok) started += 1;
      else refused.push(`${item.name}: ${reply.body.error ?? "refused"}`);
    }
    report(bulkOutcome(`Started ${plural(started, "run")}.`, "run",
                       [[skipped, "workflows, or templates that ask for values or a survey, or not yours to launch"], [refused.length, `refused (${refused.join("; ")})`]]));
    return true;
  }

  // The changed lines of each file the server would write, folded under its template's path.
  function changes(files, rows) {
    const list = element("div", "split-review");
    for (const file of files) {
      const block   = element("section", "split-file");
      const current = rows.get(file.path) ?? "";
      const head    = element("h3", "", file.path.replace(/^orgs\/[^/]+\/projects\//, ""));
      head.title = file.path;
      block.append(head, ...lineDiff(current, file.text).filter((line) => line.kind !== "same" && line.text !== "").map((line) => {
        const row = element("div", `diff-line ${line.kind}`, line.kind === "added" ? "+ " : line.kind === "removed" ? "- " : "");
        row.append(...(line.kind === "note" ? [line.text] : colourLines(line.text)));
        return row;
      }));
      list.append(block);
    }
    return list;
  }

  // The field a setting is given a value in, and its way of reading: a select for settings with
  // a few choices, a box to type in for the rest.
  function valueField(setting, choices) {
    if (setting.kind === "flag" || setting.kind === "choice" || (setting.kind === "list" && setting.pick)) {
      const options = setting.kind === "flag" ? [["yes", "Yes"], ["no", "No"]]
        : setting.kind === "choice" ? setting.options.map((name) => [name, name]) : choices[setting.pick];
      const field = element("select", "field");
      field.append(...(options.length ? options : [["", "(none to choose from)"]]).map(([value, text]) => Object.assign(element("option", "", text), { value })));
      return field;
    }
    const field = element("input", "field");
    field.autocomplete = "off";
    field.spellcheck   = false;
    field.placeholder  = setting.kind === "count" ? `${setting.min} to ${setting.max}${setting.none ? ", or none" : ""}` : "";
    return field;
  }

  async function change(rows, skipped) {
    const inventories = await fetchJson(inOrganization("api/inventories", organization)).catch(() => ({ inventories: [] }));
    const choices = { credentials: bulk.credentials().map((name) => [name, name]), ask: ASKABLE,
                      inventories: (inventories.inventories ?? []).map((item) => [item.slug, item.name]) };
    const setting = element("select", "field");
    setting.append(...SETTINGS.map((item) => Object.assign(element("option", "", item.name), { value: item.key })));
    const way = element("select", "field");
    const place = element("label", "form-field");
    const chosen = () => SETTINGS.find((item) => item.key === setting.value);
    let field;
    const redraw = () => {
      way.replaceChildren(...waysOf(chosen()).map(([value, text]) => Object.assign(element("option", "", text), { value })));
      field = valueField(chosen(), choices);
      place.replaceChildren(element("span", "name", "Value"), field);
    };
    const showField = () => { place.hidden = way.value === "clear"; };
    setting.addEventListener("change", () => { redraw(); showField(); });
    way.addEventListener("change", showField);
    redraw();
    const labelled = (text, control) => {
      const label = element("label", "form-field");
      label.append(element("span", "name", text), control);
      return label;
    };
    const detail = element("div");
    detail.append(itemList(rows), labelled("Setting", setting), labelled("Do", way), place,
                  element("p", "small muted", "A workflow has none of its own: the change goes to the templates its steps run. You see each change before it is saved."));
    if (!await confirmAction(`Change a setting of ${plural(rows.length, "thing")}?`, detail, "Continue", "Cancel", false)) return false;
    const asked = settingRequest(chosen(), way.value, field.value);
    if (asked.error) {
      report(asked.error);
      return false;
    }
    const words = changeWords(chosen(), asked);
    const reply = await send("api/config/bulk", { org: organization, ...asked,
                                                   items: rows.map((item) => ({ kind: item.kind, project: item.project, slug: item.slug })) });
    if (!reply.ok) {
      report(reply.body.error ?? `The server said ${reply.status}.`);
      return false;
    }
    const { files = [], changed = [] } = reply.body;
    if (!files.length) {
      report(bulkOutcome("", "template", leftOut(reply.body, skipped, asked.action)));
      return false;
    }
    const read    = new Map();
    const current = new Map();
    for (const file of files) {
      const found = await readFile(organization, file.path);
      read.set(file.path, found?.base ?? "");
      current.set(file.path, found?.text ?? "");
    }
    const list = element("ul", "small removal-list");
    list.append(...changed.map((item) => element("li", "", changeLine(item))));
    const left = bulkOutcome("", "template", leftOut(reply.body, skipped, asked.action));
    const sure = element("div");
    sure.append(list, changes(files, current), ...(left.startsWith("Left out") ? [element("p", "small muted", left)] : []));
    if (!await confirmAction(`${words.now} of ${plural(files.length, "template")}?`, sure, "Change", "Cancel", false)) return false;
    const saved = await send("api/config/save-many", { org: organization,
                                                       files: files.map((file) => ({ path: file.path, text: file.text, base: read.get(file.path) })) });
    if (!saved.ok) {
      const first = saved.body.problems?.[0]?.message;
      report([saved.body.error ?? `The server said ${saved.status}.`, first].filter(Boolean).join(" "));
      return false;
    }
    await reload();
    report(bulkOutcome(`${words.done} of ${plural(files.length, "template")}.`, "template", leftOut(reply.body, skipped, asked.action)));
    return true;
  }

  async function remove(rows, skipped) {
    const { deleted, refused } = await removeMany(organization, { items: rows.map((item) => ({ name: item.name, file: item.file })),
                                                                  noun: "template or workflow", nouns: "templates and workflows" });
    if (!deleted && !refused) return false;
    if (deleted) await reload();
    report(refused ? refused : bulkOutcome(`Deleted ${plural(deleted, "template or workflow", "templates and workflows")}.`, "template",
                                           [[skipped, "not yours to delete"]]));
    return Boolean(deleted);
  }

  return [
    { text: "Run", title: "Run each ticked template that asks for nothing, with its own values", allowed: (item) => item.can_launch && !isWorkflow(item)
        && !(item.ask ?? []).length && !(item.survey ?? []).length, run },
    { text: "Clone", title: "Make a copy of each ticked template or workflow", allowed: may, run: clone },
    { text: "Move to group…", title: "Move the ticked templates and workflows, all of one project, into a group", allowed: may, run: move },
    { text: "Change a setting…", title: "Change one setting of the ticked templates: add or take away a credential, inventory or tag, or set forks, verbosity and the like; a workflow's are the templates its steps run", allowed: may, run: change },
    { text: "Delete", title: "Delete the ticked templates and workflows; shows what would go first", danger: true, allowed: may, run: remove },
  ];
}


// The templates and workflows as a table, shown in the main panel (the list panel is too narrow).
// ``pick(item)`` opens one for launch, as a click in the tree does. ``lastRun(item)`` is the
// latest run of a template, null when it never ran, undefined while that is not known yet.
// ``bulk`` (see bulkActions) gives the table its tick boxes and actions.
export function buildTemplateTable(holder, rows, { pick, lastRun, bulk = null }) {
  const where  = (item) => item.group.join(" / ");
  const groups = (item) => [item.group, ...(item.also_in ?? [])].map((path) => path.join(" / ")).filter(Boolean);
  const none   = (why) => Object.assign(element("span", "small muted", "—"), { title: why });
  const inventoriesOf = (item) => (item.inventories?.length ? item.inventories : item.inventory ? [item.inventory] : []);
  return dataTable(holder, rows, {
    id: "launch-templates", search: "Find templates and workflows", sort: "name", noun: "template or workflow", nouns: "templates and workflows",
    rowKey: keyOf, pick,
    select: bulk ? { actions: bulkActions(bulk), label: (item) => `${item.name}, ${isWorkflow(item) ? "workflow" : "template"} in ${item.project_name}` } : undefined,
    columns: [
      { key: "name", label: "Name", fixed: true, value: (item) => item.name,
        render: (item) => linkTo(item.name, `#${keyOf(item)}`, item.description || `Open ${item.name} to run it`) },
      { key: "kind", label: "Kind", value: (item) => (isWorkflow(item) ? "Workflow" : "Template"), className: "small" },
      { key: "project", label: "Project", value: (item) => item.project_name, className: "small" },
      { key: "group", label: "Group", value: (item) => where(item), className: "small" },
      { key: "playbook", label: "Playbook", className: "small mono",
        value: (item) => (isWorkflow(item) ? `Workflow · ${item.steps.length} steps` : item.repository ? `${item.repository} / ${item.playbook}` : item.playbook) },
      { key: "inventories", label: "Inventories", value: (item) => inventoriesOf(item), className: "small" },
      { key: "credentials", label: "Credentials", value: (item) => item.credentials ?? [], className: "small" },
      { key: "environment", label: "Environment", value: (item) => item.environment?.name ?? "", className: "small" },
      // Runs are found by project and template; a workflow's runs are on the Runs page, with its own.
      { key: "last", label: "Last run", searched: false, value: (item) => lastRun(item)?.started ?? 0,
        render: (item) => (isWorkflow(item) ? none("A workflow's runs are on the Runs page")
          : lastRun(item) === undefined ? "" : timeNode(lastRun(item)?.started, { never: "Never run" })) },
      { key: "result", label: "Last result", searched: false,
        value: (item) => { const run = lastRun(item); return run ? (run.outcome === "running" ? "Running" : outcomeOf(run).text) : ""; },
        render: (item) => {
          const run = lastRun(item);
          if (!run) return isWorkflow(item) ? none("A workflow's runs are on the Runs page") : "";
          const { status, text } = run.outcome === "running" ? { status: "running", text: "Running" } : outcomeOf(run);
          const cell = element("span", "run-status");
          cell.append(statusShape(status), element("span", "small", text));
          return cell;
        } },
    ],
    filters: [
      { key: "kind", label: "Kind", options: (found) => [["template", "Template"], ["workflow", "Workflow"]].filter(([kind]) => found.some((item) => (item.kind ?? "template") === kind)),
        match: (item, value) => (item.kind ?? "template") === value },
      { key: "project", label: "Project", options: (found) => [...new Map(found.map((item) => [item.project, item.project_name]))].sort(([, a], [, b]) => a.localeCompare(b)),
        match: (item, value) => item.project === value },
      { key: "group", label: "Group", options: (found) => [...new Set(found.flatMap(groups))].sort().map((name) => [name, name]),
        match: (item, value) => groups(item).includes(value) },
    ],
    empty: "No templates yet. A template runs one playbook from a project with set values. Make one with New…, Template.",
    howTo: "templates/making-one", noMatch: "No template or workflow matches these filters.",
  });
}
