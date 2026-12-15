// The Launch page: templates by project, a form for what each lets people change, the
// selection check (which hosts a launch would run on, from Ansible itself), and one button
// whose label says what will happen. The list, the form's values, the check and the
// confirmation are their own modules; this one ties them together.

// =============================================================================
// Imports
// =============================================================================

import { regexToggle } from "./search.js";
import { drawBackdrops }                                     from "./backdrop.js";
import { openBuilder, unusedQuestions }                     from "./builder.js";
import { addFact, element, fillOptions, pageParts, say, setText, sayProblem, emptyState } from "./dom.js";
import { attachFill }                                        from "./fillpreview.js";
import { drawGraph }                                         from "./graph.js";
import { selectionCheck }                                    from "./launchcheck.js";
import { confirmLaunch, unusedText }                         from "./launchconfirm.js";
import { buildTemplateTable, groupsByProject, groupsFact, isWorkflow, keyOf, matches, templateTree } from "./launchtree.js";
import { FIELDS, askedValues, field, readValues, replaceField, setChoices, setLimitRequired, setVariablesCheck, showVariables } from "./launchvalues.js";
import { markCurrent }                                       from "./listrow.js";
import { openEditor }                                        from "./editor.js";
import { editReadme }                                         from "./readme.js";
import { readmePanel }                                        from "./launchreadme.js";
import { openRoleFile, rolesBlock }                          from "./roles.js";
import { backBar }                                           from "./forms.js";
import { confirmAction }                                     from "./confirm.js";
import { drawNavbar }                                        from "./navbar.js";
import { wireNewMenu }                                       from "./newmenu.js";
import { chosenOrganization, inOrganization, readOrganizations, readWritable } from "./orgs.js";
import { startPanels }                                       from "./panels.js";
import { reviewRemoval }                                     from "./removal.js";
import { fetchJson, readSession, send }                      from "./session.js";
import { drawSurvey }                                        from "./survey.js";
import { namesFromPlaybook, openTemplateForm }               from "./templateform.js";
import { plural }                                            from "./format.js";
import { webhookFact }                                       from "./webhookpanel.js";


// =============================================================================
// Constants
// =============================================================================

const page = pageParts(["count", "templates", "template-name", "template-project", "template-about", "template-facts",
   "launch-form", "launch-fields", "selection-state", "selection-hosts", "selection-tags", "selection-run",
   "selection-error", "launch-problem", "refilled", "run", "cannot-launch", "find", "presets-row", "presets",
   "survey-section", "survey", "values-section", "kinds", "workflow-graph", "selection",
   "views", "tree-hint", "templates-table", "back-to-table",
   "new-open", "new-menu", "new-workflow", "edit-workflow", "new-template", "edit-template", "edit-playbook", "readme-panel", "delete-thing", "save-preset", "builder", "new-group", "group-form", "group-project", "group-name"]);

// The list panel's two views: the tree, or a table in the main panel (kept in this browser).
const VIEW_STORAGE = "antsible-launch-view";

let organization = "";
let templates    = [];
let view         = "tree";
let templateTable = null;
// Each template's latest run (project/slug to run), from the runs list; null until asked for.
let lastRuns     = null;
let projects     = [];
let credentialNames = [];
let survey       = null;
let preset       = "";
let selection    = null;
// Every group folder, empty ones too, from the server: groups are folders, kept by a .keep file
// while nothing is in them.
let madeGroups   = [];
// A run to fill the form from (Edit and relaunch), with the template it ran; used once.
let refill       = null;
// The person's subscriptions (templates and workflows they get email about), and whether they
// can get email at all (a local account).
let subscriptions = [];
let canSubscribe  = false;


// =============================================================================
// Helpers
// =============================================================================

function chosen() {
  const wanted = decodeURIComponent(location.hash.slice(1));
  return templates.find((item) => keyOf(item) === wanted) ?? null;
}

const fact = addFact;

function savedView() {
  try {
    return localStorage.getItem(VIEW_STORAGE) === "table" ? "table" : "tree";
  } catch {
    // No storage (private window): the tree each time.
    return "tree";
  }
}

function keepView() {
  try {
    localStorage.setItem(VIEW_STORAGE, view);
  } catch {
    // Not kept; the choice holds for this visit only.
  }
}

const showProblem = (text) => setText(page.count, text);
// What may be changed at launch: what the template asks, and extra variables for someone who
// may edit it (they could open them in its file anyway; the server checks the same).
const launchAsks  = (template) => (template.can_edit && !template.ask.includes("vars") ? [...template.ask, "vars"] : template.ask);
const valuesOf    = (template) => readValues(page["launch-form"], launchAsks(template));

function runLabel(template) {
  if (isWorkflow(template)) return `Run ${template.name}, ${template.steps.length} steps`;
  const selected = selection.selected();
  if (!selected.ok) return `Run ${template.name}`;
  const count = selected.hosts.length;
  return `Run ${template.name} on ${plural(count, "host")}`;
}

// The organization's projects, for the template and workflow forms: every project, not only
// those that have templates already, or a first template could not be made here.
const projectsOf = () => projects.map((item) => ({ slug: item.slug, name: item.name }));


// =============================================================================
// Drawing
// =============================================================================

// The search box's .* toggle (search.js).
let findMode = null;

// The table's last-run columns need the runs; they are fetched when the table is first shown,
// and the table is drawn again with them.
async function loadLastRuns() {
  lastRuns = new Map();
  let runs = [];
  try {
    runs = await fetchJson(inOrganization("api/runs", organization));
  } catch {
    // The columns stay empty.
  }
  for (const run of runs) {
    if (!run.template_slug || !run.project) continue;
    const key = `${run.project}/${run.template_slug}`;
    if (!lastRuns.has(key) || lastRuns.get(key).started < run.started) lastRuns.set(key, run);
  }
  lastRuns.loaded = true;
  templateTable.draw(templates);
}

// The templates, workflows and groups read again and drawn, so a bulk action's result shows
// without leaving the page (and its message stays).
async function readAgain() {
  const [found, workflows] = await Promise.all([
    fetchJson(inOrganization("api/templates", organization)),
    fetchJson(inOrganization("api/workflows", organization)).catch(() => []),
  ]);
  templates = [...found.map((item) => ({ ...item, kind: "template" })), ...workflows];
  await readGroups();
  drawList();
  drawTemplate();
}

// Which view the list panel shows: the tree and its search, or the table beside them.
function applyView() {
  const table = view === "table";
  for (const button of page.views.querySelectorAll("button")) button.setAttribute("aria-pressed", String(button.dataset.view === view));
  for (const node of [page.find.closest(".search-with-toggle") ?? page.find, page.kinds, page.templates, page["tree-hint"]]) node.hidden = table;
  // The table has its own search and filters, so the side list is only its heading then: a strip
  // across the top, and the table takes the whole width under it.
  document.body.classList.toggle("launch-table-view", table);
}

function drawList() {
  applyView();
  if (view === "table") {
    setText(page.count, `${templates.length} to launch`);
    templateTable.draw(templates);
    if (!lastRuns) loadLastRuns().catch(() => {});
    return;
  }
  const text  = page.find.value.trim();
  const kind  = page.kinds.querySelector("[aria-pressed=true]")?.dataset.kind ?? "";
  findMode?.test();
  const found = templates.filter((item) => matches(item, text, { regex: findMode?.regex() ?? false })
                                           && (!kind || (item.kind ?? "template") === kind));
  setText(page.count, `${found.length} of ${templates.length} to launch`);
  if (!templates.length) {
    // A template runs a playbook from a project, so with no project the next step is to make one.
    if (!projects.length) {
      const note = element("p", "empty", "No templates yet. A template runs a playbook from a project, so ");
      const link = element("a", "", "make a project first");
      link.href  = `projects.html${inOrganization("", organization)}`;
      note.append(link, ".");
      page.templates.replaceChildren(note);
    } else {
      page.templates.replaceChildren(emptyState("No templates yet. Make one with New…, Template.", "templates/making-one"));
    }
    return;
  }
  page.templates.replaceChildren(...(found.length
    ? templateTree(found, { organization, madeGroups, searching: Boolean(text), problem: showProblem, removeGroup })
    : [element("p", "empty", "No templates match.")]));
  markChosen();
}

function markChosen() {
  const template = chosen();
  markCurrent(page.templates, "key", template ? keyOf(template) : null);
}

function presetChip(template, item) {
  const chip = element("button", "chip", item.label);
  chip.type  = "button";
  chip.title = `Fill the form with the ${item.label} preset`;
  chip.setAttribute("aria-pressed", "false");
  chip.addEventListener("click", () => {
    preset = item.slug;
    for (const other of page.presets.children) other.setAttribute("aria-pressed", String(other === chip));
    survey?.fill(item.answers);
    for (const [name, value] of Object.entries(item.values)) replaceField(page["launch-fields"], name, value);
    selection.soon();
  });
  return chip;
}

// Edit and relaunch: the form as the run had it, said above the form. Passwords were never kept.
function fillFromRun(template) {
  const { asked, runId, labels } = refill;
  refill = null;
  history.replaceState(history.state, "", `launch.html${inOrganization("", organization)}${location.hash}`);
  const values = askedValues(asked);
  for (const name of launchAsks(template)) {
    if (values[name] !== undefined) replaceField(page["launch-fields"], name, values[name]);
  }
  const chip = [...page.presets.children][template.presets.findIndex((item) => item.slug === asked.preset)];
  preset = chip ? asked.preset : "";
  chip?.setAttribute("aria-pressed", "true");
  const run  = element("a", "mono", runId);
  run.href   = `run.html${inOrganization("", organization)}#${encodeURIComponent(runId)}`;
  run.title  = "Open the run this form was filled from";
  const secrets = (asked.secret_answers ?? []).map((name) => labels?.[name] ?? name);
  page.refilled.replaceChildren("Filled in from run ", run, ". Change anything, then run it.",
    ...(secrets.length ? [` ${secrets.join(", ")} ${secrets.length === 1 ? "was" : "were"} not kept; type ${secrets.length === 1 ? "it" : "them"} again.`] : []));
  page.refilled.hidden = false;
}

function drawSurveyFor(item, answers) {
  page["survey-section"].hidden = !item.survey.length;
  survey = item.can_launch && item.survey.length
    ? drawSurvey(page.survey, { org: organization, project: item.project, template: item.slug }, item.survey, answers)
    : null;
  if (!survey) page.survey.replaceChildren();
}

function drawPresets(item, editable) {
  page["presets-row"].hidden = !item.presets.length && !editable;
  page.presets.replaceChildren(...item.presets.map((entry) => presetChip(item, entry)));
}

// A workflow's steps as a graph, with its survey and presets; it has no launch values of its own.
function drawWorkflow(workflow) {
  fact(page["template-facts"], "Steps", workflow.steps.map((step) => step.name).join(", "));
  webhookFact(page["template-facts"], organization, workflow, true);
  // A survey question no step reads (a workflow file edited by hand can leave one): its answer goes nowhere.
  const unused = unusedQuestions(workflow.survey ?? [], workflow.steps);
  if (unused.length) fact(page["template-facts"], "Note", element("span", "failed", unusedText(unused)));
  drawGraph(page["workflow-graph"], workflow.steps, null, null, null, { layout: workflow.layout, notes: workflow.notes });
  page["launch-fields"].replaceChildren();
  page["values-section"].hidden = true;
  drawPresets(workflow, false);
  drawSurveyFor(workflow, {});
  page.run.textContent = runLabel(workflow);
}

function drawFacts(template) {
  const facts = page["template-facts"];
  // A playbook that cannot be read: the server refuses to launch it, and says why.
  if (template.problem) {
    const pointer = template.can_edit ? " Edit playbook opens it, to fix it." : "";
    fact(facts, "Problem", element("span", "failed", `${template.problem}${pointer}`));
  }
  fact(facts, "Playbook", template.repository ? `${template.repository} / ${template.playbook}` : template.playbook);
  if (template.inventories?.length) {
    const holder = element("dd");
    holder.append(...template.inventories.flatMap((slug, index) => {
      const link = element("a", "", slug);
      link.href  = `inventory.html${inOrganization("", organization)}#${encodeURIComponent(`i:${slug}`)}`;
      link.title = `Open the ${slug} inventory`;
      return index ? [", ", link] : [link];
    }));
    facts.append(element("dt", "", "Inventories"), holder);
  } else fact(facts, "Inventory", template.inventory);
  fact(facts, "Credentials", template.credentials.join(", "));
  if (template.environment) {
    // Where its project's runs happen, with a way straight to changing it.
    const { slug, name } = template.environment;
    const place  = `environments.html${inOrganization("", organization)}#environments/${encodeURIComponent(slug)}`;
    const holder = element("dd");
    const open   = Object.assign(element("a", "", name), { href: place, title: `Open the ${name} environment` });
    const change = Object.assign(element("a", "small", "Edit"), { href: `${place}/edit`, title: `Change what the ${name} environment installs` });
    holder.append(open, " · ", change);
    facts.append(element("dt", "", "Environment"), holder);
  }
  // A value the template takes from the server's template defaults says so.
  const from = (name) => (template.from_server?.includes(name) ? " (server default)" : "");
  fact(facts, "Forks", `${template.forks}${from("forks")}`);
  if (template.require_limit) fact(facts, "Limit", "Required: it does not run without one");
  if (template.become) fact(facts, "Become", `On${from("become")}`);
  if (template.strategy) fact(facts, "Strategy", `${{ linear: "Linear: each task on every host, then the next", free: "Free: each host at its own pace", host_pinned: "Host pinned: each host at its own pace" }[template.strategy] ?? template.strategy}${from("strategy")}`);
  webhookFact(facts, organization, template, false);
  if (template.time_limit) fact(facts, "Time limit", `${plural(template.time_limit, "minute")}${from("time_limit")}`);
  else if (template.own?.includes("time_limit")) fact(facts, "Time limit", "None");
  // The repository's ansible.cfg passes through an allowlist; say what it does not give.
  const { ignored = [], warnings = [] } = template.ansible_cfg ?? {};
  for (const warning of warnings) fact(facts, "Note", warning);
  if (ignored.length) {
    const list = element("span", "mono small", ignored.join(", "));
    list.title = "These settings in the repository's ansible.cfg are not used: they could write files, load code or run commands on this server. An organization's administrators may allow one for this project in its project.yml (ansible_cfg: allow).";
    fact(facts, "Ignored from ansible.cfg", list);
  }
  for (const [name, value] of Object.entries(template.defaults)) {
    if (template.ask.includes(name)) continue;
    const shown = Array.isArray(value) ? value.join(", ") : typeof value === "object" ? showVariables(value) : String(value);
    if (shown && shown !== "false" && shown !== "0") fact(facts, FIELDS[name].label, `${shown === "true" ? "On" : shown}${from(name)}`);
  }
}

// "Email me": this person's subscription to the template or workflow shown.
function subscribeChoice(item) {
  const thing = `${isWorkflow(item) ? "workflow" : "template"}:${item.project}/${item.slug}`;
  const current = subscriptions.find((entry) => entry.thing === thing)?.when ?? "";
  const box = element("select", "field small-field");
  fillOptions(box, [["", "No"], ["failure", "When it fails"], ["fixed", "When it works again"], ["always", "After every run"]]);
  box.value = current;
  box.title = "Email you about its runs, at your account's address";
  box.addEventListener("change", async () => {
    const kept = subscriptions.filter((entry) => entry.thing !== thing);
    if (box.value) kept.push({ thing, when: box.value });
    const result = await send("api/preferences/options", { options: { subscriptions: kept.length ? kept : null } });
    if (result.ok) subscriptions = result.body.options.subscriptions ?? [];
  });
  return box;
}

function drawTemplate() {
  const template = chosen();
  closeBuilder();
  page["edit-workflow"].hidden = !isWorkflow(template);
  page["edit-template"].hidden = !template || isWorkflow(template) || !template.can_edit;
  page["edit-playbook"].hidden = !template || isWorkflow(template) || !template.can_edit;
  page["save-preset"].hidden   = !template || isWorkflow(template) || !template.can_edit;
  page["delete-thing"].hidden  = !template?.can_edit;
  page["delete-thing"].title   = template ? `Delete the ${isWorkflow(template) ? "workflow" : "template"} ${template.name}: shows what would be removed first` : "";
  page["edit-workflow"].title  = template?.split ? "Edits the workflow's own file and its steps' files together" : "";
  markChosen();
  preset = "";
  page.refilled.hidden = true;
  page["launch-form"].hidden    = !template?.can_launch;
  page["cannot-launch"].hidden  = !template || template.can_launch;
  // In the table view, nothing chosen shows the table, and a template has a way back to it.
  page["templates-table"].hidden = Boolean(template) || view !== "table";
  page["back-to-table"].hidden   = !template || view !== "table";
  if (!template) {
    setText(page["template-name"], view === "table" ? "Templates and workflows" : templates.length ? "Choose a template" : "No templates yet");
    setText(page["template-project"], view === "table" ? "Choose one to run it." : "");
    setText(page["template-about"], "");
    page["template-facts"].replaceChildren();
    readme.hide();
    readmeFor = "";
    page["workflow-graph"].hidden = true;
    return;
  }
  setText(page["template-name"], template.name);
  const parent = element("a", "", template.project_name);
  parent.href  = `projects.html${inOrganization("", organization)}#${encodeURIComponent(template.project)}`;
  parent.title = "Open the project this belongs to";
  const parts = ["in ", parent];
  if (!isWorkflow(template)) {
    const runs = element("a", "", "its runs");
    runs.href  = `runs.html${inOrganization("", organization)}#template=${encodeURIComponent(`${template.project}/${template.slug}`)}`;
    runs.title = "The Runs page, showing only this template's runs";
    parts.push(" · ", runs);
  }
  page["template-project"].replaceChildren(...parts);
  setText(page["template-about"], template.description);
  page["template-facts"].replaceChildren();
  page["workflow-graph"].hidden = !isWorkflow(template);
  page.selection.hidden         = isWorkflow(template);
  groupsFact(page["template-facts"], template, organization, showProblem);
  if (canSubscribe) fact(page["template-facts"], "Email me", subscribeChoice(template));
  if (isWorkflow(template)) {
    drawWorkflow(template);
    return;
  }
  drawFacts(template);
  drawReadme(template).catch(() => {});
  setLimitRequired(template.require_limit);
  setVariablesCheck(async (text) => {
    const reply = await send("api/launch/check-vars", { org: organization, project: template.project,
                                                         template: template.slug, text });
    return reply.ok ? reply.body : null;
  });
  page["launch-fields"].replaceChildren(...launchAsks(template).map((name) => field(name, template.defaults[name])));
  if (!template.ask.includes("vars") && template.can_edit) {
    page["launch-fields"].append(element("p", "small muted", "Extra variables are offered to you because you may edit this template; others launching it cannot set them."));
  }
  for (const name of ["limit", "tags", "skip_tags"]) {
    const box = page["launch-fields"].querySelector(`[name="${name}"]`);
    if (box) attachFill(box, () => ({ org: organization, project: template.project, template: template.slug,
                                      answers: plainAnswers(template) }));
  }
  page["values-section"].hidden = !launchAsks(template).length;
  drawPresets(template, template.can_edit);
  const refilling = refill && refill.key === keyOf(template) ? refill : null;
  drawSurveyFor(template, refilling?.asked.answers ?? {});
  if (refilling) fillFromRun(template);
  page.run.textContent = runLabel(template);
  selection.soon();
}


// =============================================================================
// Editing
// =============================================================================

// The builder takes the detail panel's place while it is open.
function closeBuilder() {
  page.builder.hidden = true;
  page.builder.replaceChildren();
  for (const id of ["template-about", "template-facts", "launch-form", "templates-table"]) page[id].classList.remove("away");
}

function openAway(title) {
  for (const id of ["template-about", "template-facts", "launch-form", "templates-table"]) page[id].classList.add("away");
  page["back-to-table"].hidden = true;
  page["workflow-graph"].hidden = true;
  page.builder.hidden = false;
  page["edit-workflow"].hidden = true;
  page["edit-template"].hidden = true;
  page["edit-playbook"].hidden = true;
  page["delete-thing"].hidden  = true;
  if (title) {
    setText(page["template-name"], title);
    setText(page["template-project"], "");
  }
}

function build(workflow) {
  openAway(workflow ? "" : "New workflow");
  openBuilder(page.builder, organization, workflow, templates, projectsOf(), (saved) => {
    if (saved) location.reload();
    else drawTemplate();
  });
}

// Deleting a template or workflow removes its file, or its folder with its pieces. Schedules,
// workflow steps or links that still name it stop the review until they are changed.
function removeChosen() {
  const template = chosen();
  openAway("");
  reviewRemoval(page.builder, organization, {
    what: `the ${isWorkflow(template) ? "workflow" : "template"} ${template.name}`, file: template.file,
    back: drawTemplate,
    done: () => {
      history.replaceState(history.state, "", location.pathname + location.search);
      location.reload();
    },
  });
}

function editTemplate(template, options = {}) {
  openAway(template ? "" : "New template");
  openTemplateForm(page.builder, organization, template, projectsOf(), groupsByProject(templates, madeGroups), (saved, key) => {
    if (saved && key) history.replaceState(history.state, "", `#${key.split("/").map(encodeURIComponent).join("/")}`);
    if (saved) location.reload();
    else drawTemplate();
  }, options);
}

// The playbook a template runs, in the editor, where it can be written here: a project whose
// files are a folder on this server. Otherwise, why not, with the way to its project.
// The playbook's readme in its panel beside the template. Only the latest template drawn gets
// its readme, however the answers arrive.
let readmeFor = "";
const readme = readmePanel(page["readme-panel"]);
async function drawReadme(template) {
  const key = isWorkflow(template) ? "" : `${template.project}/${template.slug}`;
  readmeFor = key;
  readme.hide();
  if (!key) return;
  const ask   = { project: template.project, repository: template.repository, path: template.playbook };
  const found = await fetchJson(inOrganization(`api/playbook?${new URLSearchParams(ask)}`, organization));
  if (readmeFor !== key) return;
  readme.show(found?.readme, () => {
    readme.hide();
    openAway(`Readme of ${template.playbook}`);
    editReadme(page.builder, organization, ask, found.readme, (saved) => {
      drawTemplate();
      if (saved) say(page.refilled, `Saved ${found.readme.path}.`);
    });
  });
}

async function editPlaybook(template) {
  openAway(`Playbook ${template.playbook}`);
  const ask  = { project: template.project, repository: template.repository, path: template.playbook };
  const done = (saved) => {
    drawTemplate();
    if (saved) say(page.refilled, `Saved ${template.playbook}.`);
  };
  let found;
  try {
    found = await fetchJson(inOrganization(`api/playbook?${new URLSearchParams(ask)}`, organization));
  } catch (error) {
    found = { writable: false, why: error.message };
  }
  // The roles it loads, under the editor: opening one of their files leaves the playbook's
  // editor (asking first when its text was changed), and coming back reopens it.
  let changed = false;
  const roles = rolesBlock(found.roles, async (file) => {
    if (changed && !await confirmAction(`Leave ${template.playbook}?`, "Its changes are not saved.",
                                        "Leave it", "Stay", false)) return;
    openAway(`Role file ${file}`);
    openRoleFile(page.builder, organization, ask, file, (saved) => {
      editPlaybook(template);
      if (saved) say(page.refilled, `Saved ${file}.`);
    });
  });
  if (found.writable) {
    openEditor(page.builder, organization, { path: template.playbook, text: found.text, base: found.base }, done, null, null, {
      endpoints: { check: "api/playbook/check", save: "api/playbook/save", extra: ask },
      within: { text: (text) => { changed = text !== found.text; } },
    });
    if (roles) page.builder.append(roles);
    return;
  }
  const project = element("a", "", `Open ${template.project_name}`);
  project.href  = `projects.html${inOrganization("", organization)}#${encodeURIComponent(template.project)}`;
  page.builder.replaceChildren(backBar(() => done(false)), element("p", "small", found.why || "This playbook cannot be changed here."),
                               element("p", "small", project), ...(roles ? [roles] : []));
}

// What the launch form holds now, as a new preset: the launch values that differ from the
// template's, and the survey answers but never passwords.
function saveAsPreset() {
  const template = chosen();
  const values = Object.fromEntries(Object.entries(valuesOf(template)).filter(([name, value]) =>
    name !== "vars" && JSON.stringify(value) !== JSON.stringify(template.defaults[name])));
  editTemplate(template, { start: 4, extra: { slug: "", label: "", answers: plainAnswers(template), values } });
}

// The survey answers so far, without passwords.
function plainAnswers(template) {
  const secret = new Set(template.survey.filter((question) => question.type === "password").map((question) => question.name));
  return Object.fromEntries(Object.entries(survey?.answers() ?? {}).filter(([name]) => !secret.has(name)));
}

async function readGroups() {
  const reply = await fetchJson(inOrganization("api/groups", organization)).catch(() => ({ groups: [] }));
  const seen  = new Map(reply.groups.map((item) => [`${item.project}/${item.groups.join("/")}`, item]));
  madeGroups  = [...seen.values()];
}

// A new group is a folder made at once, under the project's templates; a workflow moved in
// later makes its own beside it.
async function makeGroup(event) {
  event.preventDefault();
  const groups = page["group-name"].value.split("/").map((part) => part.trim()).filter(Boolean);
  if (!groups.length || groups.some((part) => !/^[A-Za-z0-9_@+ -][A-Za-z0-9_.@+ -]{0,59}$/.test(part) || part.endsWith(".d"))) {
    setText(page.count, "A group name is letters, digits, spaces and - _ . @ +; use / to nest.");
    return;
  }
  const project = page["group-project"].value;
  const path = [`orgs/${organization}/projects/${project}/templates`, ...groups].join("/");
  const reply = await send("api/config/group", { org: organization, path });
  if (!reply.ok) {
    sayProblem(page.count, reply.body, "The group could not be made.");
    return;
  }
  page["group-name"].value = "";
  page["group-form"].hidden = true;
  await readGroups();
  drawList();
  // Said once the list is drawn (drawing sets the count): an empty group shows only in the
  // tree, so the table would otherwise look as if nothing happened.
  const where = page["group-project"].selectedOptions[0]?.textContent ?? project;
  setText(page.count, `Made the group “${groups.join(" / ")}” in ${where}.${view === "table"
    ? " Empty groups show in the Tree view; tick rows here and use Move to group… to put things in it." : ""}`);
}

// Remove an empty group's folder, in templates and workflows alike.
async function removeGroup(folder) {
  let removed = false;
  for (const kind of ["templates", "workflows"]) {
    const path  = [`orgs/${organization}/projects/${folder.project}/${kind}`, ...folder.groups].join("/");
    const reply = await send("api/config/group/remove", { org: organization, path });
    removed ||= reply.ok;
    if (!reply.ok && reply.status !== 404) sayProblem(page.count, reply.body, "The group could not be removed.");
  }
  if (removed) {
    await readGroups();
    drawList();
  }
}


// =============================================================================
// Launching
// =============================================================================

function confirmContext(workflow) {
  return { workflow, selected: selection.selected(),
           selectionError: selection.fresh() ? page["selection-error"].textContent
             : "Not checked with these values (Run selection check); Ansible will decide when it runs.",
           answers: survey?.answers() ?? {}, preset };
}

// A refusal's message, with a Help link when the server gave one.
function launchProblem(text, body = null) {
  if (body?.help) sayProblem(page["launch-problem"], body);
  else say(page["launch-problem"], text);
}

async function launchWorkflow(workflow) {
  if (!(await confirmLaunch(workflow, {}, confirmContext(true)))) return;
  page.run.disabled = true;
  const result = await send("api/workflow/launch", { org: organization, project: workflow.project,
                                                     workflow: workflow.slug, preset,
                                                     answers: survey?.answers() ?? {} });
  page.run.disabled = false;
  if (!result.ok) {
    launchProblem(result.body.error ?? `The server said ${result.status}.`, result.body);
    return;
  }
  location.href = `workflow.html${inOrganization("", organization)}#${encodeURIComponent(result.body.run)}`;
}

async function launch(event) {
  event.preventDefault();
  const template = chosen();
  launchProblem(null);
  if (isWorkflow(template)) {
    await launchWorkflow(template);
    return;
  }
  let values;
  try {
    values = valuesOf(template);
  } catch (error) {
    launchProblem(error.message);
    return;
  }
  // A template that needs a limit says so here, before the confirmation (the server says it too).
  if (template.require_limit && !String(values.limit ?? template.defaults?.limit ?? "").trim()) {
    launchProblem(`${template.name} needs a limit: say which hosts or groups to run on.`);
    page["launch-fields"].querySelector('[name="limit"]')?.focus();
    return;
  }
  // The confirmation names the hosts only when a check was run with these values.
  if (!(await confirmLaunch(template, values, confirmContext(false)))) return;
  page.run.disabled = true;
  const result = await send("api/launch", { org: organization, project: template.project,
                                            template: template.slug, values, preset,
                                            answers: survey?.answers() ?? {} });
  page.run.disabled = false;
  if (!result.ok) {
    launchProblem(result.body.error ?? `The server said ${result.status}.`, result.body);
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
  // The table waits with its ant while the templates come, when it is what opens.
  view = savedView();
  templateTable = buildTemplateTable(page["templates-table"], null, {
    pick: (item) => { location.hash = keyOf(item); },
    lastRun: (item) => (lastRuns?.loaded ? lastRuns.get(`${item.project}/${item.slug}`) ?? null : undefined),
    bulk: { organization, groups: () => groupsByProject(templates, madeGroups), credentials: () => credentialNames, report: showProblem, reload: readAgain },
  });
  page["templates-table"].hidden = view !== "table" || Boolean(location.hash);
  selection = selectionCheck(
    { state: page["selection-state"], hosts: page["selection-hosts"], tags: page["selection-tags"],
      error: page["selection-error"], form: page["launch-form"], run: page["selection-run"] },
    { organization, keyOf, values: valuesOf,
      current: () => { const template = chosen(); return template?.can_launch && !isWorkflow(template) ? template : null; },
      drawn: (template) => { page.run.textContent = runLabel(template); } });
  const [found, workflows, known, writable, inventories, credentials] = await Promise.all([
    fetchJson(inOrganization("api/templates", organization)),
    fetchJson(inOrganization("api/workflows", organization)).catch(() => []),
    fetchJson(inOrganization("api/projects", organization)).catch(() => []),
    readWritable(organization),
    fetchJson(inOrganization("api/inventories", organization)).catch(() => ({ inventories: [] })),
    fetchJson(inOrganization("api/credentials", organization)).catch(() => ({ credentials: [] })),
  ]);
  // What a template that asks for inventories or credentials offers at launch: those this
  // person may see; the server refuses any they may not use.
  setChoices("inventories", inventories.inventories.map((item) => [item.slug, item.name]));
  credentialNames = (credentials.credentials ?? []).map((item) => item.name);
  setChoices("credentials", credentialNames.map((name) => [name, name]));
  // Only the projects this person may add to: New… offers nothing where saving would be refused.
  projects  = known.filter((project) => writable.projects.includes(project.slug));
  for (const id of ["new-template", "new-workflow", "new-group"]) page[id].hidden = !projects.length;
  templates = [...found.map((item) => ({ ...item, kind: "template" })), ...workflows];
  const [session, preferences] = await Promise.all([readSession(), fetchJson("api/preferences").catch(() => ({ options: {} }))]);
  canSubscribe  = session.method === "local";
  subscriptions = preferences.options?.subscriptions ?? [];
  await readGroups();
  const from = new URLSearchParams(location.search).get("from");
  if (from) {
    const run = await fetchJson(inOrganization(`api/launch-of?run=${encodeURIComponent(from)}`, organization)).catch(() => null);
    if (run) refill = { key: `${run.project_slug}/${run.template_slug}`, asked: run.asked, labels: run.labels, runId: from };
  }
  // The search box gets its .* toggle before the first draw, so a view hides the box and the toggle together.
  findMode = regexToggle(page.find, drawList);
  drawList();
  page.find.addEventListener("input", drawList);
  for (const button of page.kinds.querySelectorAll("button")) {
    button.addEventListener("click", () => {
      for (const other of page.kinds.querySelectorAll("button")) other.setAttribute("aria-pressed", String(other === button));
      drawList();
    });
  }
  // The table is what opens in its view; the tree opens on its first template.
  for (const button of page.views.querySelectorAll("button")) {
    button.addEventListener("click", () => {
      view = button.dataset.view;
      keepView();
      // The table shows when nothing is chosen; the tree always has something chosen.
      if (view === "table") history.replaceState(history.state, "", location.pathname + location.search);
      else if (!location.hash && templates.length) history.replaceState(history.state, "", `#${keyOf(templates[0])}`);
      drawList();
      drawTemplate();
    });
  }
  if (!location.hash && templates.length && view === "tree") history.replaceState(history.state, "", `#${keyOf(templates[0])}`);
  page["launch-fields"].addEventListener("input", () => selection.soon());
  wireNewMenu(page["new-open"], page["new-menu"]);
  page["new-workflow"].addEventListener("click", () => build(null));
  page["new-template"].addEventListener("click", () => editTemplate(null));
  page["edit-template"].addEventListener("click", () => editTemplate(chosen()));
  page["edit-playbook"].addEventListener("click", () => editPlaybook(chosen()));
  page["delete-thing"].addEventListener("click", removeChosen);
  page["save-preset"].addEventListener("click", saveAsPreset);
  page["new-group"].addEventListener("click", () => {
    page["group-form"].hidden = !page["group-form"].hidden;
    fillOptions(page["group-project"], projects.map((project) => [project.slug, project.name]));
    page["group-name"].focus();
  });
  page["group-form"].addEventListener("submit", makeGroup);
  page["edit-workflow"].addEventListener("click", () => build(chosen()));
  page["launch-form"].addEventListener("submit", launch);
  addEventListener("hashchange", drawTemplate);
  drawTemplate();
  makeFromAddress();
}

// Projects' "Make a template" opens this page with the playbook to run in the address
// (?make=template&project=…&repository=…&playbook=…&play=…): the new template's form, filled in. The
// request leaves the address at once, so a reload does not start another.
function makeFromAddress() {
  const asked = new URLSearchParams(location.search);
  if (asked.get("make") !== "template") return;
  const playbook = asked.get("playbook") ?? "";
  const fill = { project: asked.get("project") ?? "", repository: asked.get("repository") ?? "", playbook,
                 ...namesFromPlaybook(playbook, asked.get("play") ?? "") };
  history.replaceState(history.state, "", `launch.html${inOrganization("", organization)}${location.hash}`);
  editTemplate(null, { fill });
}

start().catch((error) => setText(page.count, `Templates could not be read: ${error.message}`));
