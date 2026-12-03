// The Launch page: templates by project, a form for what each lets people change, the
// selection check (which hosts a launch would run on, from Ansible itself), and one button
// whose label says what will happen.

// =============================================================================
// Imports
// =============================================================================

import { drawBackdrops }                                     from "./backdrop.js";
import { element, setText }                                  from "./dom.js";
import { drawNavbar }                                        from "./navbar.js";
import { chosenOrganization, inOrganization, readOrganizations } from "./orgs.js";
import { fetchJson, send }                                   from "./session.js";
import { statusShape, workflowShape }                        from "./shapes.js";
import { drawGraph }                                         from "./graph.js";
import { openTemplateForm }                                  from "./templateform.js";
import { openBuilder }                                       from "./builder.js";
import { drawSurvey }                                        from "./survey.js";
import { startPanels }                                       from "./panels.js";
import { confirmAction }                                     from "./confirm.js";


// =============================================================================
// Constants
// =============================================================================

const CHECK_DELAY_MS = 500;
const SHOWN_HOSTS    = 60;
const CLOSED_STORAGE = "antsible-launch-closed";

const page = Object.fromEntries(
  ["count", "templates", "template-name", "template-project", "template-about", "template-facts",
   "launch-form", "launch-fields", "selection-state", "selection-hosts", "selection-tags",
   "selection-error", "launch-problem", "refilled", "run", "cannot-launch", "find", "presets-row", "presets",
   "survey-section", "survey", "values-section", "kinds", "workflow-graph", "selection",
   "new-workflow", "edit-workflow", "new-template", "edit-template", "save-preset", "builder", "new-group", "group-form", "group-project", "group-name"]
    .map((id) => [id, document.getElementById(id)]));

const FIELDS = {
  limit    : { label: "Limit",            help: "Hosts or groups, separated by commas. Empty runs on every host the playbook targets." },
  tags     : { label: "Only tags",        help: "Run only tasks with these tags, separated by commas." },
  skip_tags: { label: "Skip tags",        help: "Leave out tasks with these tags." },
  check    : { label: "Check run",        help: "Report what would change without changing anything." },
  diff     : { label: "Show changes",     help: "Show what changes in files and templates." },
  verbosity: { label: "Detail",           help: "How much Ansible says: 0 is normal, 4 is everything." },
  vars     : { label: "Variables",        help: "One per line, as name = value. Values are text unless they look like numbers, true or false." },
};

let organization = "";
let templates    = [];
let checking     = null;
let selected     = { hosts: [], ok: false };
let survey       = null;
const seenTags   = new Map();
let preset       = "";
let closed       = readClosed();
// A run to fill the form from (Edit and relaunch), with the template it ran; used once.
let refill       = null;
// Groups made on this page that hold nothing yet: folders appear on disk when something moves in.
const madeGroups = [];


// =============================================================================
// Helpers
// =============================================================================

// Workflows are marked ``w:`` in the address, since a template and a workflow may share a name.
function keyOf(item) {
  return `${item.kind === "workflow" ? "w:" : ""}${item.project}/${item.slug}`;
}

function chosen() {
  const wanted = decodeURIComponent(location.hash.slice(1));
  return templates.find((item) => keyOf(item) === wanted) ?? null;
}

const isWorkflow = (item) => item?.kind === "workflow";

function readClosed() {
  try {
    return new Set(JSON.parse(localStorage.getItem(CLOSED_STORAGE) ?? "[]"));
  } catch {
    return new Set();
  }
}

function rememberClosed() {
  try {
    localStorage.setItem(CLOSED_STORAGE, JSON.stringify([...closed]));
  } catch {
    // Remembered only for this page, then.
  }
}

function matches(template, text) {
  if (!text) return true;
  return [template.name, template.description, template.project_name, template.playbook, ...template.group]
    .some((part) => part.toLowerCase().includes(text));
}

function fact(list, term, value) {
  if (!value) return;
  list.append(element("dt", "", term), element("dd", "", value));
}

function words(list) {
  return list.split(",").map((item) => item.trim()).filter(Boolean);
}

// "name = value" lines into variables. Numbers, true and false keep their type.
function parseVariables(text) {
  const variables = {};
  for (const [index, line] of text.split("\n").entries()) {
    if (!line.trim()) continue;
    const at = line.indexOf("=");
    if (at < 1) throw new Error(`Line ${index + 1} needs “name = value”.`);
    const name  = line.slice(0, at).trim();
    const value = line.slice(at + 1).trim();
    variables[name] = value === "true" ? true : value === "false" ? false
                    : /^-?\d+(\.\d+)?$/.test(value) ? Number(value) : value;
  }
  return variables;
}

function showVariables(variables) {
  return Object.entries(variables).map(([name, value]) => `${name} = ${value}`).join("\n");
}


// =============================================================================
// Drawing
// =============================================================================

function templateRow(template, searching) {
  const row  = element("a", "home-run file-row");
  row.href   = `#${keyOf(template)}`;
  row.dataset.key = keyOf(template);
  const text = element("span", "home-run-text");
  const where = searching && template.group.length ? `${template.group.join(" / ")} · ` : "";
  const what  = isWorkflow(template) ? `Workflow · ${template.steps.length} steps` : template.playbook;
  text.append(element("span", "home-run-name", template.name),
              element("span", "small muted", `${where}${what}`));
  const mark = isWorkflow(template) ? workflowShape() : statusShape(template.can_launch ? "ok" : null);
  row.append(mark, text, element("span"));
  return row;
}

// Projects, then each template's groups, as folders that fold. Searching opens every folder
// holding a match without changing what is remembered.
function treeOf(found) {
  const root = { folders: new Map(), templates: [] };
  const into = (project, name, groups) => {
    let place = root;
    for (const [index, part] of [name, ...groups].entries()) {
      if (!place.folders.has(part)) {
        place.folders.set(part, { folders: new Map(), templates: [], project, groups: groups.slice(0, index) });
      }
      place = place.folders.get(part);
    }
    return place;
  };
  for (const extra of madeGroups) into(extra.project, extra.project_name, extra.groups);
  for (const template of found) {
    into(template.project, template.project_name, template.group).templates.push(template);
    for (const groups of template.also_in ?? []) {
      into(template.project, template.project_name, groups).templates.push({ ...template, linkedIn: groups });
    }
  }
  return root;
}

// Where a thing's file (or .d folder, or a link to it) sits, for moving it.
function placeOf(item) {
  const home = item.file.replace(/\/(template|workflow)\.yml$/, "");
  if (!item.linkedIn) return home;
  const kind = item.kind === "workflow" ? "workflows" : "templates";
  const name = home.split("/").pop();
  return [`orgs/${organization}/projects/${item.project}/${kind}`, ...item.linkedIn, name].join("/");
}

async function moveInto(key, folder) {
  const item = templates.find((entry) => keyOf(entry) === key.replace(/\|linked$/, "")) ;
  if (!item || item.project !== folder.project) return;
  const kind = item.kind === "workflow" ? "workflows" : "templates";
  const from = key.endsWith("|linked") ? dragged?.place : placeOf(item);
  const to   = [`orgs/${organization}/projects/${folder.project}/${kind}`, ...folder.groups].join("/");
  const reply = await send("api/config/move", { org: organization, from, to });
  if (!reply.ok) {
    setText(page.count, reply.body.error ?? "It could not be moved.");
    return;
  }
  location.reload();
}

let dragged = null;

// Also show a thing in another group: a link to it in that group's folder.
async function linkInto(key, folder) {
  const item = templates.find((entry) => keyOf(entry) === key.replace(/\|linked$/, ""));
  if (!item || item.project !== folder.project) return;
  const kind = item.kind === "workflow" ? "workflows" : "templates";
  const from = item.file.replace(/\/(template|workflow)\.yml$/, "");
  const to   = [`orgs/${organization}/projects/${folder.project}/${kind}`, ...folder.groups].join("/");
  const reply = await send("api/config/link", { org: organization, from, to });
  if (!reply.ok) {
    setText(page.count, reply.body.error ?? "It could not be linked.");
    return;
  }
  location.reload();
}

// The groups a thing is in, its own first; those it is linked into can be left.
function groupsFact(facts, item) {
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
        const kind = item.kind === "workflow" ? "workflows" : "templates";
        const name = item.file.replace(/\/(template|workflow)\.yml$/, "").split("/").pop();
        const path = [`orgs/${organization}/projects/${item.project}/${kind}`, ...groups, name].join("/");
        const reply = await send("api/config/unlink", { org: organization, path });
        if (reply.ok) location.reload();
        else setText(page.count, reply.body.error ?? "It could not be taken out.");
      });
      chip.append(leave);
    }
    holder.append(chip);
  }
  facts.append(element("dt", "", "Groups"), holder);
}

function dropTarget(node, folder) {
  node.addEventListener("dragover", (event) => {
    if (!dragged || dragged.project !== folder.project) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = event.ctrlKey || event.altKey ? "link" : "move";
    node.classList.add("drop-here");
  });
  node.addEventListener("dragleave", () => node.classList.remove("drop-here"));
  node.addEventListener("drop", (event) => {
    event.preventDefault();
    event.stopPropagation();
    node.classList.remove("drop-here");
    if (dragged && (event.ctrlKey || event.altKey)) linkInto(dragged.key, folder);
    else if (dragged) moveInto(dragged.key, folder);
  });
}

function countIn(folder) {
  return folder.templates.length + [...folder.folders.values()].reduce((sum, inner) => sum + countIn(inner), 0);
}

function drawFolder(folder, path, searching) {
  const nodes = [];
  for (const [name, inner] of folder.folders) {
    const key     = [...path, name].join("\u001f");
    const details = element("details", "tree-group");
    details.open  = searching || !closed.has(key);
    const summary = element("summary");
    summary.append(element("span", "tree-name", name), element("span", "small muted", String(countIn(inner))));
    const body = element("div", "tree-body");
    body.append(...drawFolder(inner, [...path, name], searching));
    if (!body.childElementCount) body.append(element("p", "small muted tree-empty", "Drag templates or workflows here."));
    details.append(summary, body);
    details.addEventListener("toggle", () => {
      if (searching) return;
      if (details.open) closed.delete(key);
      else closed.add(key);
      rememberClosed();
    });
    dropTarget(summary, inner);
    dropTarget(body, inner);
    nodes.push(details);
  }
  return [...nodes, ...folder.templates.map((template) => {
    const row = templateRow(template, searching);
    row.draggable = true;
    row.addEventListener("dragstart", (event) => {
      dragged = { key: `${keyOf(template)}${template.linkedIn ? "|linked" : ""}`, project: template.project,
                  place: placeOf(template) };
      event.dataTransfer.effectAllowed = "linkMove";
      event.dataTransfer.setData("text/plain", template.name);
    });
    row.addEventListener("dragend", () => { dragged = null; });
    if (template.linkedIn) row.classList.add("linked");
    return row;
  })];
}

function drawList() {
  const text  = page.find.value.trim().toLowerCase();
  const found = templates.filter((template) => matches(template, text));
  const kind  = page.kinds.querySelector("[aria-pressed=true]")?.dataset.kind ?? "";
  const shown = kind ? found.filter((item) => (item.kind ?? "template") === kind) : found;
  found.splice(0, found.length, ...shown);
  setText(page.count, `${found.length} of ${templates.length} to launch`);
  if (!templates.length) {
    page.templates.replaceChildren(element("p", "empty", "No templates yet. Each lives in projects/<name>/templates/."));
    return;
  }
  page.templates.replaceChildren(...(found.length ? drawFolder(treeOf(found), [], Boolean(text))
    : [element("p", "empty", "No templates match.")]));
  markChosen();
}

function markChosen() {
  const template = chosen();
  for (const row of page.templates.querySelectorAll("[data-key]")) {
    row.setAttribute("aria-current", String(Boolean(template) && row.dataset.key === keyOf(template)));
  }
}

function presetChip(template, item) {
  const chip = element("button", "chip", item.label);
  chip.type  = "button";
  chip.setAttribute("aria-pressed", "false");
  chip.addEventListener("click", () => {
    preset = item.slug;
    for (const other of page.presets.children) other.setAttribute("aria-pressed", String(other === chip));
    survey?.fill(item.answers);
    for (const [name, value] of Object.entries(item.values)) {
      const replaced = field(name, value);
      page["launch-fields"].querySelector(`[name="${name}"]`)?.closest("label").replaceWith(replaced);
    }
    checkSoon();
  });
  return chip;
}

function field(name, value) {
  const about = FIELDS[name];
  const label = element("label", name === "check" || name === "diff" ? "form-field bool" : "form-field");
  let input;
  if (name === "check" || name === "diff") {
    input = element("input");
    input.type    = "checkbox";
    input.checked = value;
  } else if (name === "verbosity") {
    input = element("select", "field");
    input.append(...[0, 1, 2, 3, 4].map((level) => {
      const option = element("option", "", String(level));
      option.value = String(level);
      return option;
    }));
    input.value = String(value);
  } else if (name === "vars") {
    input = element("textarea", "field");
    input.rows  = 4;
    input.value = showVariables(value);
  } else {
    input = element("input", "field");
    input.value = Array.isArray(value) ? value.join(", ") : value;
  }
  input.name = name;
  input.spellcheck = false;
  label.append(element("span", "name", about.label), input, element("span", "help", about.help));
  return label;
}

function valuesOf(template) {
  const form   = page["launch-form"];
  const values = {};
  for (const name of template.ask) {
    const input = form.querySelector(`[name="${name}"]`);
    if (!input) continue;
    if (name === "check" || name === "diff") values[name] = input.checked;
    else if (name === "verbosity")         values[name] = Number(input.value);
    else if (name === "vars")              values[name] = parseVariables(input.value);
    else if (name === "limit")             values[name] = input.value.trim();
    else                                   values[name] = words(input.value);
  }
  return values;
}

function runLabel(template) {
  if (isWorkflow(template)) return `Run ${template.name}, ${template.steps.length} steps`;
  if (!selected.ok) return `Run ${template.name}`;
  const count = selected.hosts.length;
  return `Run ${template.name} on ${count} host${count === 1 ? "" : "s"}`;
}

// The launch values a run was given, by the form's names.
function askedValues(asked) {
  return { limit: asked.limit, tags: asked.tags, skip_tags: asked.skip_tags, check: asked.check,
           diff: asked.diff, verbosity: asked.verbosity, vars: asked.variables };
}

// Edit and relaunch: the form as the run had it, said above the form. Passwords were never kept.
function fillFromRun(template) {
  const { asked, runId, labels } = refill;
  refill = null;
  history.replaceState(history.state, "", `launch.html${inOrganization("", organization)}${location.hash}`);
  const values = askedValues(asked);
  for (const name of template.ask) {
    if (values[name] === undefined) continue;
    page["launch-fields"].querySelector(`[name="${name}"]`)?.closest("label").replaceWith(field(name, values[name]));
  }
  const chip = [...page.presets.children][template.presets.findIndex((item) => item.slug === asked.preset)];
  preset = chip ? asked.preset : "";
  chip?.setAttribute("aria-pressed", "true");
  const run  = element("a", "mono", runId);
  run.href   = `run.html${inOrganization("", organization)}#${encodeURIComponent(runId)}`;
  const secrets = (asked.secret_answers ?? []).map((name) => labels?.[name] ?? name);
  page.refilled.replaceChildren("Filled in from run ", run, ". Change anything, then run it.",
    ...(secrets.length ? [` ${secrets.join(", ")} ${secrets.length === 1 ? "was" : "were"} not kept; type ${secrets.length === 1 ? "it" : "them"} again.`] : []));
  page.refilled.hidden = false;
}

function drawTemplate() {
  const template = chosen();
  closeBuilder();
  page["edit-workflow"].hidden = !isWorkflow(template);
  page["edit-template"].hidden = !template || isWorkflow(template) || !template.can_edit;
  page["save-preset"].hidden   = !template || isWorkflow(template) || !template.can_edit;
  page["edit-workflow"].title  = template?.split ? "Edits the workflow's own file and its steps' files together" : "";
  markChosen();
  preset = "";
  page.refilled.hidden = true;
  page["launch-form"].hidden    = !template?.can_launch;
  page["cannot-launch"].hidden  = !template || template.can_launch;
  if (!template) {
    setText(page["template-name"], templates.length ? "Choose a template" : "No templates yet");
    return;
  }
  setText(page["template-name"], template.name);
  const parent = element("a", "", template.project_name);
  parent.href  = `projects.html${inOrganization("", organization)}#${encodeURIComponent(template.project)}`;
  parent.title = "Open the project this belongs to";
  page["template-project"].replaceChildren("in ", parent);
  setText(page["template-about"], template.description);
  const facts = page["template-facts"];
  facts.replaceChildren();
  page["workflow-graph"].hidden = !isWorkflow(template);
  page.selection.hidden         = isWorkflow(template);
  groupsFact(facts, template);
  if (isWorkflow(template)) {
    drawWorkflow(template);
    return;
  }
  fact(facts, "Playbook", template.repository ? `${template.repository} / ${template.playbook}` : template.playbook);
  if (template.inventories?.length) {
    const holder = element("dd");
    holder.append(...template.inventories.flatMap((slug, index) => {
      const link = element("a", "", slug);
      link.href  = `inventory.html${inOrganization("", organization)}#${encodeURIComponent(`i:${slug}`)}`;
      return index ? [", ", link] : [link];
    }));
    facts.append(element("dt", "", "Inventories"), holder);
  } else fact(facts, "Inventory", template.inventory);
  fact(facts, "Keys", template.keys.join(", "));
  for (const [name, value] of Object.entries(template.defaults)) {
    if (template.ask.includes(name)) continue;
    const shown = Array.isArray(value) ? value.join(", ") : typeof value === "object" ? showVariables(value) : String(value);
    if (shown && shown !== "false" && shown !== "0") fact(facts, FIELDS[name].label, shown);
  }
  page["launch-fields"].replaceChildren(...template.ask.map((name) => field(name, template.defaults[name])));
  page["values-section"].hidden = !template.ask.length;
  page["presets-row"].hidden    = !template.presets.length && !template.can_edit;
  page.presets.replaceChildren(...template.presets.map((item) => presetChip(template, item)));
  page["survey-section"].hidden = !template.survey.length;
  const refilling = refill && refill.key === keyOf(template) ? refill : null;
  survey = template.can_launch && template.survey.length
    ? drawSurvey(page.survey, { org: organization, project: template.project, template: template.slug }, template.survey,
                 refilling?.asked.answers ?? {})
    : null;
  if (!survey) page.survey.replaceChildren();
  if (refilling) fillFromRun(template);
  page.run.textContent = runLabel(template);
  checkSoon();
}


// The builder takes the detail panel's place while it is open.
function closeBuilder() {
  page.builder.hidden = true;
  page.builder.replaceChildren();
  for (const id of ["template-about", "template-facts", "launch-form"]) page[id].classList.remove("away");
}

function build(workflow) {
  for (const id of ["template-about", "template-facts", "launch-form"]) page[id].classList.add("away");
  page["workflow-graph"].hidden = true;
  page.builder.hidden = false;
  page["edit-workflow"].hidden = true;
  page["edit-template"].hidden = true;
  if (!workflow) {
    setText(page["template-name"], "New workflow");
    setText(page["template-project"], "");
  }
  const projects = [...new Map(templates.map((item) => [item.project, { slug: item.project, name: item.project_name }])).values()];
  openBuilder(page.builder, organization, workflow, templates, projects, (saved) => {
    if (saved) location.reload();
    else drawTemplate();
  });
}

// What the launch form holds now, as a new preset: the launch values that differ from the
// template's, and the survey answers but never passwords.
function saveAsPreset() {
  const template = chosen();
  const values = Object.fromEntries(Object.entries(valuesOf(template)).filter(([name, value]) =>
    name !== "vars" && JSON.stringify(value) !== JSON.stringify(template.defaults[name])));
  const secret = new Set(template.survey.filter((question) => question.type === "password").map((question) => question.name));
  const answers = Object.fromEntries(Object.entries(survey?.answers() ?? {}).filter(([name]) => !secret.has(name)));
  editTemplate(template, { start: 4, extra: { slug: "", label: "", answers, values } });
}

// Each project's groups, from where its templates and workflows sit and the groups made here.
function groupsByProject() {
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

function editTemplate(template, options = {}) {
  for (const id of ["template-about", "template-facts", "launch-form"]) page[id].classList.add("away");
  page["workflow-graph"].hidden = true;
  page.builder.hidden = false;
  page["edit-workflow"].hidden = true;
  page["edit-template"].hidden = true;
  if (!template) {
    setText(page["template-name"], "New template");
    setText(page["template-project"], "");
  }
  const projects = [...new Map(templates.map((item) => [item.project, { slug: item.project, name: item.project_name }])).values()];
  openTemplateForm(page.builder, organization, template, projects, groupsByProject(), (saved, key) => {
    if (saved && key) history.replaceState(history.state, "", `#${key.split("/").map(encodeURIComponent).join("/")}`);
    if (saved) location.reload();
    else drawTemplate();
  }, options);
}

// A workflow's steps as a graph, with its survey and presets; it has no launch values of its own.
function drawWorkflow(workflow) {
  fact(page["template-facts"], "Steps", workflow.steps.map((step) => step.name).join(", "));
  drawGraph(page["workflow-graph"], workflow.steps, null, null, null, { layout: workflow.layout, notes: workflow.notes });
  page["launch-fields"].replaceChildren();
  page["values-section"].hidden = true;
  page["presets-row"].hidden    = !workflow.presets.length;
  page.presets.replaceChildren(...workflow.presets.map((item) => presetChip(workflow, item)));
  page["survey-section"].hidden = !workflow.survey.length;
  survey = workflow.can_launch && workflow.survey.length
    ? drawSurvey(page.survey, { org: organization, project: workflow.project, template: workflow.slug }, workflow.survey, {})
    : null;
  if (!survey) page.survey.replaceChildren();
  page.run.textContent = runLabel(workflow);
}

// What a launch will do, laid out for the confirmation: the hosts, the values that change, the
// survey answers (passwords only said to be given), the preset, and a workflow's steps.
function launchSummary(item, values) {
  const holder = element("div", "launch-summary");
  const facts  = element("dl", "facts");
  const add = (term, value) => {
    if (value === undefined || value === null || value === "") return;
    const cell = element("dd");
    cell.append(value);
    facts.append(element("dt", "", term), cell);
  };
  if (!isWorkflow(item)) {
    const hosts = element("div", "host-chips");
    if (selected.ok) {
      hosts.append(...selected.hosts.slice(0, SHOWN_HOSTS).map((host) => element("span", "chip", host)));
      if (selected.hosts.length > SHOWN_HOSTS) hosts.append(element("span", "small muted", `and ${selected.hosts.length - SHOWN_HOSTS} more`));
      add(`Hosts (${selected.hosts.length})`, selected.hosts.length ? hosts : "None: the limit matches no host");
    } else {
      add("Hosts", page["selection-error"].textContent || "They could not be listed; Ansible will decide when it runs.");
    }
    for (const name of item.ask) {
      const value = values[name];
      if (name === "vars") {
        const lines = Object.entries(value ?? {}).map(([key, item]) => `${key} = ${typeof item === "object" ? JSON.stringify(item) : item}`);
        add(FIELDS.vars.label, lines.length ? element("pre", "mono small", lines.join("\n")) : "");
      } else if (typeof value === "boolean") add(FIELDS[name].label, value ? "Yes" : "No");
      else if (Array.isArray(value)) add(FIELDS[name].label, value.join(", "));
      else if (name === "limit") add(FIELDS.limit.label, value || "Every host the playbook targets");
      else add(FIELDS[name].label, String(value));
    }
  } else {
    const steps = element("ol", "launch-steps");
    steps.append(...item.steps.map((step) => element("li", "", `${step.name}: ${step.action === "sync" ? "sync the project" : step.action === "switch" ? `choose by ${step.target}` : `run ${step.target}`}`)));
    add("Steps", steps);
  }
  const answers = survey?.answers() ?? {};
  for (const question of item.survey ?? []) {
    if (!(question.name in answers)) continue;
    const value = answers[question.name];
    add(question.label, question.type === "password" ? "Given (not shown, never kept)"
      : Array.isArray(value) ? value.join(", ") : String(value));
  }
  add("Preset", item.presets.find((entry) => entry.slug === preset)?.label);
  holder.append(facts);
  return holder;
}

async function confirmLaunch(item, values) {
  return confirmAction(`Run ${item.name}?`, launchSummary(item, values), "Run", "Go back", false);
}

async function launchWorkflow(workflow) {
  if (!(await confirmLaunch(workflow, {}))) return;
  page.run.disabled = true;
  const result = await send("api/workflow/launch", { org: organization, project: workflow.project,
                                                     workflow: workflow.slug, preset,
                                                     answers: survey?.answers() ?? {} });
  page.run.disabled = false;
  if (!result.ok) {
    page["launch-problem"].hidden = false;
    setText(page["launch-problem"], result.body.error ?? `The server said ${result.status}.`);
    return;
  }
  location.href = `workflow.html${inOrganization("", organization)}#${encodeURIComponent(result.body.run)}`;
}


// =============================================================================
// Selection check
// =============================================================================

// The playbook's tags as chips: a click ticks a tag (only these run), another crosses it out
// (skip it), a third clears it. They fill the Only tags and Skip tags fields, which stay
// editable by hand.
function drawTagPicker(template, tags) {
  const holder = page["selection-tags"];
  const only = page["launch-form"].querySelector('[name="tags"]');
  const skip = page["launch-form"].querySelector('[name="skip_tags"]');
  if (!tags.length || (!only && !skip)) {
    holder.replaceChildren(...(tags.length ? [element("span", "small muted", `Tags in this playbook: ${tags.join(", ")}`)] : []));
    return;
  }
  const read  = (box) => new Set(box ? words(box.value) : []);
  const write = (box, set) => {
    if (!box) return;
    box.value = [...set].join(", ");
    box.dispatchEvent(new Event("input", { bubbles: true }));
  };
  const draw = () => {
    const ticked = read(only), crossed = read(skip);
    holder.replaceChildren(element("span", "small muted", "Tags in this playbook:"), ...tags.map((tag) => {
      const state = ticked.has(tag) ? "only" : crossed.has(tag) ? "skip" : "";
      const chip  = element("button", `chip tag-chip ${state}`, `${state === "only" ? "✓ " : state === "skip" ? "✕ " : ""}${tag}`);
      chip.type   = "button";
      chip.title  = { only: "Runs only tagged tasks; click to skip it instead", skip: "Skipped; click to clear",
                      "": "Click to run only this tag" }[state];
      chip.setAttribute("aria-label", `${tag}: ${state === "only" ? "only this" : state === "skip" ? "skipped" : "not chosen"}`);
      chip.addEventListener("click", () => {
        const nextOnly = read(only), nextSkip = read(skip);
        if (state === "" && only) nextOnly.add(tag);
        else if ((state === "only" || (state === "" && !only)) && skip) {
          nextOnly.delete(tag);
          nextSkip.add(tag);
        } else {
          nextOnly.delete(tag);
          nextSkip.delete(tag);
        }
        write(only, nextOnly);
        write(skip, nextSkip);
        draw();
      });
      return chip;
    }));
  };
  draw();
}

function drawSelection(template, result) {
  selected = { hosts: result.hosts, ok: !result.error };
  setText(page["selection-state"], result.error ? "Could not list the hosts"
    : `${result.hosts.length} host${result.hosts.length === 1 ? "" : "s"}`);
  page["selection-hosts"].replaceChildren(...result.hosts.slice(0, SHOWN_HOSTS).map((host) => element("span", "chip", host)));
  if (result.hosts.length > SHOWN_HOSTS) {
    page["selection-hosts"].append(element("span", "small muted", `and ${result.hosts.length - SHOWN_HOSTS} more`));
  }
  // Ansible lists only the chosen tags once some are chosen, so remember every tag seen.
  const seen = seenTags.get(keyOf(template)) ?? new Set();
  for (const tag of result.tags) seen.add(tag);
  seenTags.set(keyOf(template), seen);
  drawTagPicker(template, [...seen].sort());
  page["selection-error"].hidden = !result.error;
  setText(page["selection-error"], result.error);
  page.run.textContent = runLabel(template);
}

async function check() {
  const template = chosen();
  if (!template?.can_launch || isWorkflow(template)) return;
  let values;
  try {
    values = valuesOf(template);
  } catch (error) {
    drawSelection(template, { hosts: [], tags: [], error: error.message });
    return;
  }
  setText(page["selection-state"], "Checking…");
  const result = await send("api/launch/preview", { org: organization, project: template.project,
                                                     template: template.slug, values });
  if (chosen() !== template) return;
  drawSelection(template, result.ok ? result.body : { hosts: [], tags: [], error: result.body.error });
}

function checkSoon() {
  clearTimeout(checking);
  checking = setTimeout(() => check().catch(() => {}), CHECK_DELAY_MS);
}


// =============================================================================
// Launching
// =============================================================================

async function launch(event) {
  event.preventDefault();
  const template = chosen();
  page["launch-problem"].hidden = true;
  if (isWorkflow(template)) {
    await launchWorkflow(template);
    return;
  }
  let values;
  try {
    values = valuesOf(template);
  } catch (error) {
    page["launch-problem"].hidden = false;
    setText(page["launch-problem"], error.message);
    return;
  }
  // The hosts shown must be the ones these values select, so check again first.
  await check().catch(() => {});
  if (!(await confirmLaunch(template, values))) return;
  page.run.disabled = true;
  const result = await send("api/launch", { org: organization, project: template.project,
                                            template: template.slug, values, preset,
                                            answers: survey?.answers() ?? {} });
  page.run.disabled = false;
  if (!result.ok) {
    page["launch-problem"].hidden = false;
    setText(page["launch-problem"], result.body.error ?? `The server said ${result.status}.`);
    return;
  }
  location.href = `run.html${inOrganization("", organization)}#${encodeURIComponent(result.body.run)}`;
}


// =============================================================================
// Loading
// =============================================================================

async function start() {
  drawNavbar("launch");
  startPanels("launch");
  drawBackdrops();
  const { organizations } = await readOrganizations();
  organization = chosenOrganization(organizations);
  const [found, workflows] = await Promise.all([
    fetchJson(inOrganization("api/templates", organization)),
    fetchJson(inOrganization("api/workflows", organization)).catch(() => []),
  ]);
  templates = [...found.map((item) => ({ ...item, kind: "template" })), ...workflows];
  const from = new URLSearchParams(location.search).get("from");
  if (from) {
    const run = await fetchJson(inOrganization(`api/launch-of?run=${encodeURIComponent(from)}`, organization)).catch(() => null);
    if (run) refill = { key: `${run.project_slug}/${run.template_slug}`, asked: run.asked, labels: run.labels, runId: from };
  }
  drawList();
  page.find.addEventListener("input", drawList);
  for (const button of page.kinds.querySelectorAll("button")) {
    button.addEventListener("click", () => {
      for (const other of page.kinds.querySelectorAll("button")) other.setAttribute("aria-pressed", String(other === button));
      drawList();
    });
  }
  if (!location.hash && templates.length) history.replaceState(history.state, "", `#${keyOf(templates[0])}`);
  page["launch-fields"].addEventListener("input", checkSoon);
  page["new-workflow"].addEventListener("click", () => build(null));
  page["new-template"].addEventListener("click", () => editTemplate(null));
  page["edit-template"].addEventListener("click", () => editTemplate(chosen()));
  page["save-preset"].addEventListener("click", saveAsPreset);
  page["new-group"].addEventListener("click", () => {
    page["group-form"].hidden = !page["group-form"].hidden;
    page["group-project"].replaceChildren(...[...new Map(templates.map((item) => [item.project, item.project_name]))]
      .map(([slug, name]) => { const option = element("option", "", name); option.value = slug; return option; }));
    page["group-name"].focus();
  });
  page["group-form"].addEventListener("submit", (event) => {
    event.preventDefault();
    const groups = page["group-name"].value.split("/").map((part) => part.trim()).filter(Boolean);
    if (!groups.length || groups.some((part) => !/^[A-Za-z0-9_@+ -][A-Za-z0-9_.@+ -]{0,59}$/.test(part) || part.endsWith(".d"))) {
      setText(page.count, "A group name is letters, digits, spaces and - _ . @ +; use / to nest.");
      return;
    }
    const project = page["group-project"].value;
    madeGroups.push({ project, project_name: templates.find((item) => item.project === project)?.project_name ?? project, groups });
    page["group-name"].value = "";
    page["group-form"].hidden = true;
    drawList();
  });
  page["edit-workflow"].addEventListener("click", () => build(chosen()));
  page["launch-form"].addEventListener("submit", launch);
  addEventListener("hashchange", drawTemplate);
  drawTemplate();
}

start().catch((error) => setText(page.count, `Templates could not be read: ${error.message}`));
