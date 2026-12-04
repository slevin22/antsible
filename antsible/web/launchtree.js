// The Launch page's list: templates and workflows by project and group, as folders (groups are
// folders on disk). Dragging moves a thing into a group; with Ctrl or Alt it links it there too.
// The same things are also a table (the page's second view), for comparing them.

// =============================================================================
// Imports
// =============================================================================

import { matcher } from "./search.js";
import { dataTable }                from "./datatable.js";
import { element, linkTo }          from "./dom.js";
import { timeNode }                 from "./format.js";
import { outcomeOf }                from "./homeview.js";
import { listRow }                  from "./listrow.js";
import { send }                     from "./session.js";
import { statusShape, workflowShape } from "./shapes.js";
import { drawTree, treeOf }         from "./tree.js";


// =============================================================================
// Constants
// =============================================================================

const CLOSED_STORAGE = "antsible-launch-closed";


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


// The templates and workflows as a table, shown in the main panel (the list panel is too narrow).
// ``pick(item)`` opens one for launch, as a click in the tree does. ``lastRun(item)`` is the
// latest run of a template, null when it never ran, undefined while that is not known yet.
export function buildTemplateTable(holder, rows, { pick, lastRun }) {
  const where  = (item) => item.group.join(" / ");
  const groups = (item) => [item.group, ...(item.also_in ?? [])].map((path) => path.join(" / ")).filter(Boolean);
  const none   = (why) => Object.assign(element("span", "small muted", "—"), { title: why });
  const inventoriesOf = (item) => (item.inventories?.length ? item.inventories : item.inventory ? [item.inventory] : []);
  return dataTable(holder, rows, {
    id: "launch-templates", search: "Find templates and workflows", sort: "name", noun: "template or workflow", nouns: "templates and workflows",
    rowKey: keyOf, pick,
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
