// Building a workflow in the GUI: steps added, joined and changed with forms and a live graph.
// The builder only writes the workflow's file: "Save" turns the steps into YAML and
// opens it in the config editor, which checks it, shows the change and saves it.

// =============================================================================
// Imports
// =============================================================================

import { element, setText, emptyState }                  from "./dom.js";
import { backBar, choice, folderFollows, folderName, input, labelled, numberField, numberIn, pointAt, radios }  from "./forms.js";
import { confirmAction }                                  from "./confirm.js";
import { openEditor }                                    from "./editor.js";
import { openExample }                                   from "./examples.js";
import { pieceName, piecesIn, reviewFiles }              from "./filereview.js";
import { attachFill }                                    from "./fillpreview.js";
import { drawGraph, markNode }                           from "./graph.js";
import { inOrganization }                                from "./orgs.js";
import { pickMany, pickOne }                              from "./pickmany.js";
import { pickPeople }                                    from "./principals.js";
import { drawPresetEditor, presetYaml, presetsProblem, tagFits } from "./preseteditor.js";
import { drawSurveyEditor, questionYaml, surveyProblem } from "./surveyeditor.js";
import { readValue, showValue }                          from "./templateform.js";
import { webhookFields, webhookYaml }                    from "./webhookfields.js";
import { toYaml }                                        from "./yamlout.js";


// =============================================================================
// Constants
// =============================================================================

const DOES     = [["run", "Run a template"], ["workflow", "Run a workflow"], ["sync", "Sync the project"], ["switch", "Choose a branch"],
                  ["approve", "Wait for approval"], ["email", "Send an email"], ["webhook", "Call a webhook"]];
const OUTCOMES = [["succeeded", "succeeds"], ["failed", "fails"], ["finished", "finishes either way"]];
const NAME     = /^[a-z0-9][a-z0-9_-]{0,40}$/;
const SLUG     = /^[a-z0-9][a-z0-9_-]{0,62}$/;
// What a switch's case may be (config/workflows.py), and what a step's tag may be: a tag, or
// one of the workflow's answers filled in at launch.
const CASE     = /^[A-Za-z0-9_.:-]{1,60}$/;
const ANSWER   = /^\{\{\s*workflow\.[A-Za-z_][A-Za-z0-9_]*\s*\}\}$/;
// How long an approval waits, in minutes (config/workflows.py).
const WAIT     = { min: 1, max: 43200 };

export const caseFits = (text) => (text === "default" ? "“default” is always a case; leave it out"
  : CASE.test(text) || "Letters, digits and . : _ - only, up to 60");
export const stepTagFits = (text) => (ANSWER.test(text) ? true : tagFits(text));

// What a step waiting on another is waiting for, in words ("to fail"); a switch's case is a route.
const WAITS_FOR = { succeeded: "to succeed", failed: "to fail", finished: "to finish" };
const waitsFor  = (wanted) => WAITS_FOR[wanted] ?? `to choose “${wanted}”`;

// The steps that wait on step ``name``, each with what it waits for and what else it waits on.
export function dependentsOf(steps, name) {
  return steps.filter((item) => item.name !== name && name in item.after)
    .map((item) => ({ name: item.name, wanted: item.after[name], others: Object.keys(item.after).filter((key) => key !== name) }));
}

// The steps without ``name``. Those that waited on it stop doing so; with ``passOn`` they wait on
// what it waited on instead (its entries as they are, never over one of their own), and a step
// that had only it takes its convergence too.
export function withoutStep(steps, name, passOn = false) {
  const gone = steps.find((item) => item.name === name);
  const rest = steps.filter((item) => item !== gone);
  for (const item of rest) {
    if (!(name in item.after)) continue;
    const only = Object.keys(item.after).length === 1;
    delete item.after[name];
    if (!passOn || !gone) continue;
    for (const [before, wanted] of Object.entries(gone.after)) item.after[before] ??= wanted;
    if (only) item.join = gone.join;
  }
  return rest;
}

// ``steps`` with ``added`` put in front of step ``name``: it takes over what that step waited for
// (its ``after`` and ``join``), and that step then waits only for it, to succeed. Steps that wait
// on ``name`` are left as they are.
export function withStepBefore(steps, name, added) {
  const target = steps.find((item) => item.name === name);
  if (!target) return [...steps, added];
  added.after  = { ...target.after };
  added.join   = target.join;
  target.after = { [added.name]: "succeeded" };
  target.join  = "all";
  return [...steps.slice(0, steps.indexOf(target)), added, ...steps.slice(steps.indexOf(target))];
}

// The survey questions no step reads, as ``workflow.name``: they ask something that goes nowhere.
export function unusedQuestions(survey, steps) {
  const text = JSON.stringify(steps.map(({ name, after, ...rest }) => rest));
  return survey.filter((question) => question.name && !new RegExp(`workflow\\.${question.name}(?![A-Za-z0-9_])`).test(text))
    .map((question) => question.name);
}


// =============================================================================
// Helpers
// =============================================================================

function stepYaml(step) {
  const out = {};
  if (step.action === "run") out.run = step.target;
  if (step.action === "workflow") out.workflow = step.target;
  if (step.action === "sync") out.sync = "project";
  if (step.action === "switch") {
    out.switch = step.target;
    out.cases  = step.cases;
  }
  if (step.action === "email") {
    out.email = { to: step.call?.to?.length ? step.call.to : ["team:"], subject: step.call?.subject || "Workflow update",
                  ...(step.call?.text ? { text: step.call.text } : {}) };
  }
  if (step.action === "webhook") {
    out.webhook = { url: step.call?.url || "https://", ...(step.call?.method && step.call.method !== "POST" ? { method: step.call.method } : {}),
                    ...(step.call?.credential ? { credential: step.call.credential } : {}), ...(step.call?.body !== undefined ? { body: step.call.body } : {}) };
  }
  if (step.action === "approve") {
    out.approve = step.approvers?.length ? step.approvers : ["team:"];
    if (step.message) out.message = step.message;
    if (step.wait) out.wait = step.wait;
    if (step.wait && step.when_late === "wait") out.when_late = "wait";
  }
  const after = Object.entries(step.after);
  if (after.length) out.after = after.every(([, wanted]) => wanted === "succeeded") && after.length === 1
    ? after[0][0] : step.after;
  if (step.join === "any") out.join = "any";
  if (step.when) out.when = step.when;
  if (step.action === "run") Object.assign(out, step.preset ? { preset: step.preset } : {}, step.values, { answers: step.answers });
  if (step.action === "workflow" && Object.keys(step.answers ?? {}).length) out.answers = step.answers;
  return out;
}

// The workflow's own file in a .d folder: everything but its steps, and leaving out survey
// questions and presets that live in pieces of their own.
function headYaml(workflow, pieces) {
  return `${toYaml({
    name: workflow.name, description: workflow.description,
    // Written only when on: every step that runs a template then needs a limit.
    require_limit: workflow.require_limit ? true : undefined,
    survey: Object.fromEntries(workflow.survey.filter((question) => !pieces.survey.has(question.name))
      .map((question) => [question.name, questionYaml(question)])),
    presets: Object.fromEntries(workflow.presets.filter((preset) => !pieces.presets.has(preset.slug))
      .map((preset) => [preset.slug, presetYaml(preset)])),
    layout: Object.fromEntries(Object.entries(workflow.layout ?? {})
      .filter(([name]) => workflow.steps.some((step) => step.name === name))),
    notes: Object.fromEntries((workflow.notes ?? []).map((note) => [note.name, note.at ? { text: note.text, at: note.at } : { text: note.text }])),
    notify: workflow.notify?.to?.length ? workflow.notify : undefined,
    webhook: webhookYaml(workflow.webhook),
  })}\n`;
}

// What a new connection from ``from`` waits for: a switch's first case, or success.
function firstOutcome(from) {
  return from?.action === "switch" ? from.cases[0] ?? "default" : "succeeded";
}

// A piece's name, as the server reads it: the file name less any leading order number.

// The workflow as the text of its file.
export function workflowYaml(workflow) {
  return `${toYaml({
    name: workflow.name, description: workflow.description,
    // Written only when on: every step that runs a template then needs a limit.
    require_limit: workflow.require_limit ? true : undefined,
    survey: Object.fromEntries(workflow.survey.map((question) => [question.name, questionYaml(question)])),
    presets: Object.fromEntries(workflow.presets.map((preset) => [preset.slug, presetYaml(preset)])),
    steps: Object.fromEntries(workflow.steps.map((step) => [step.name, stepYaml(step)])),
    layout: Object.fromEntries(Object.entries(workflow.layout ?? {})
      .filter(([name]) => workflow.steps.some((step) => step.name === name))),
    notes: Object.fromEntries((workflow.notes ?? []).map((note) => [note.name, note.at ? { text: note.text, at: note.at } : { text: note.text }])),
    notify: workflow.notify?.to?.length ? workflow.notify : undefined,
    webhook: webhookYaml(workflow.webhook),
  })}\n`;
}


// =============================================================================
// Core logic
// =============================================================================

// Open the builder in ``container``. ``workflow`` is an existing workflow's view, or null for a
// new one; ``templates`` are the templates that steps may run. ``done(saved)`` closes it.
export function openBuilder(container, organization, workflow, templates, projects, done) {
  const reopen = (parsed) => openBuilder(container, organization, { ...parsed, file: path() }, templates,
                                         projects, done);
  const draft = structuredClone(workflow ?? {
    kind: "workflow", project: projects[0]?.slug ?? "", slug: "", name: "", description: "",
    group: [], survey: [], presets: [], steps: [], file: "", require_limit: false,
  });
  draft.layout ??= {};
  draft.notes  ??= [];
  let chosen = draft.steps[0]?.name ?? null;
  let chosenNote = null;
  let chosenLine = null;

  const head  = element("div", "builder-head");
  const graph = element("div", "wf-holder builder-graph");
  const form  = element("div", "builder-form");
  const note  = element("p", "small failed");
  note.hidden = true;
  const add   = element("button", "button", "Add a step");
  const addBefore = element("button", "button", "Add a step before");
  addBefore.title = "A new step the chosen one waits for, taking over what it waited for";
  const addNote = element("button", "button", "Add a note");
  const tidy  = element("button", "button", "Tidy up");
  tidy.title  = "Forget where steps were dragged, and lay them out again";
  const save  = element("button", "button-primary", "Save");
  const look  = element("button", "button", "Review the change");
  const code  = element("button", "button", "Edit as text");
  const quit  = element("button", "button", "Cancel");
  const actions = element("div", "form-actions");
  actions.append(add, addBefore, addNote, tidy, save, look, code, quit);
  if (!workflow) code.textContent = "Start from an example";
  const body = element("div", "builder-body");
  body.append(graph, form);
  // The survey and presets, folded away until wanted.
  const extras = element("div", "builder-extras");
  const fold = (title, count, fill) => {
    const part = element("details", "builder-fold");
    const summary = element("summary", "section-title", `${title} (${count})`);
    const holder = element("div");
    const hint   = element("p", "small failed");
    hint.hidden  = true;
    part.append(summary, hint, holder);
    part.addEventListener("toggle", () => { if (part.open && !holder.childElementCount) fill(holder); }, { once: false });
    return Object.assign(part, { hint, summary, holder });
  };
  draft.survey = draft.survey.map((question) => ({ ...question, label: question.label === question.name ? "" : question.label }));
  const surveyFold = fold("Survey", draft.survey.length, (holder) => drawSurveyEditor(holder, draft.survey));
  extras.append(surveyFold,
                fold("Presets", draft.presets.length, (holder) => drawPresetEditor(holder, draft.presets, draft.survey)),
                fold("Launch by webhook", draft.webhook?.provider ? "on" : "off", (holder) => holder.replaceChildren(webhookFields(draft))));
  container.replaceChildren(backBar(() => done(false), "Leave without saving", workflow ? `‹ ${workflow.name}` : "‹ Launch"), head, body, extras, note, actions);
  // Questions no step reads are said in the survey's heading and under it: an answer only reaches
  // a step that maps it ({{ workflow.name }} in a launch value).
  function hintSurvey() {
    const unused = unusedQuestions(draft.survey, draft.steps);
    surveyFold.hint.hidden = !unused.length;
    setText(surveyFold.hint, unused.length === 1
      ? `“${unused[0]}” is not used by any step, so its answer goes nowhere. Pass it to a step with {{ workflow.${unused[0]} }} in a launch value.`
      : `${unused.map((name) => `“${name}”`).join(", ")} are not used by any step, so their answers go nowhere. Pass one to a step with {{ workflow.name }} in a launch value.`);
    setText(surveyFold.summary, `Survey (${draft.survey.length}${unused.length ? `, ${unused.length} unused` : ""})`);
  }
  for (const kind of ["input", "change", "click"]) surveyFold.holder.addEventListener(kind, () => setTimeout(hintSurvey));

  const finished = () => ({ ...draft, survey: draft.survey.map((question) => ({ ...question, label: question.label || question.name })) });
  // What is wrong in a step's number boxes while the draft holds nothing for it, by step: the
  // problem checks then refuse to save, and the step is marked.
  const wrongs = new Map();
  const stepWrong = (step) => Object.values(wrongs.get(step) ?? {})[0] ?? "";
  const formProblem = () => surveyProblem(draft.survey) || presetsProblem(draft.presets)
    || draft.steps.map((step) => (stepWrong(step) ? `${step.name}: ${stepWrong(step)}` : "")).find(Boolean) || "";
  // The organization's token credentials, for a webhook step; filled in once fetched (the
  // picker reads this list whenever it opens).
  const tokens = [];
  fetch(inOrganization("api/credentials", organization)).then((reply) => (reply.ok ? reply.json() : { credentials: [] }))
    .then((view) => tokens.push(...view.credentials.filter((credential) => credential.kind === "token").map((credential) => credential.name).sort()))
    .catch(() => {});

  // Templates a step may run, the workflow's own project's first.
  const targets = () => templates.filter((item) => item.kind !== "workflow")
    .sort((a, b) => Number(b.project === draft.project) - Number(a.project === draft.project))
    .map((item) => [item.project === draft.project ? item.slug : `${item.project}/${item.slug}`,
                    `${item.name}${item.project === draft.project ? "" : ` (${item.project_name})`}`]);
  // The other workflows a step may run, named as the file names them (project/slug elsewhere).
  const flows = () => templates.filter((item) => item.kind === "workflow" && !(workflow && item.project === workflow.project && item.slug === workflow.slug))
    .sort((a, b) => Number(b.project === draft.project) - Number(a.project === draft.project))
    .map((item) => [item.project === draft.project ? item.slug : `${item.project}/${item.slug}`,
                    `${item.name}${item.project === draft.project ? "" : ` (${item.project_name})`}`]);
  const flowOf = (target) => templates.find((item) => item.kind === "workflow"
    && (item.project === draft.project ? item.slug === target || item.name === target
                                       : `${item.project}/${item.slug}` === target));
  const templateOf = (target) => templates.find((item) => item.kind !== "workflow"
    && (item.project === draft.project ? item.slug === target || item.name === target
                                       : `${item.project}/${item.slug}` === target));

  function drawHead() {
    const name = input(draft.name, "Release the website");
    name.addEventListener("input", () => { draft.name = name.value; });
    const about = input(draft.description, "What it does, in a sentence");
    about.addEventListener("input", () => { draft.description = about.value; });
    const group = input(draft.group.join(" / "), "Deploys / Web");
    group.addEventListener("input", () => { draft.group = group.value.split("/").map((part) => part.trim()).filter(Boolean); });
    // Every step that runs a template needs a limit: a step with none is stopped, so nothing runs
    // on every host by slip.
    const need = element("label", "small require-limit");
    const needBox = element("input");
    needBox.type = "checkbox";
    needBox.checked = Boolean(draft.require_limit);
    needBox.addEventListener("change", () => { draft.require_limit = needBox.checked; });
    need.title = "Stop a step that would run with an empty limit (its own, or its template's)";
    need.append(needBox, " Require a limit on every step");
    head.replaceChildren(labelled("Name", name, "", { required: true }), labelled("Description", about), need);
    if (!workflow) {
      const project = choice(projects.map((item) => [item.slug, item.name]), draft.project);
      project.addEventListener("change", () => { draft.project = project.value; });
      const file = folderName(input(draft.slug, "release"));
      file.addEventListener("input", () => { draft.slug = file.value.trim(); });
      folderFollows(name, file);
      head.append(labelled("Project", project, "", { required: true }), labelled("File name", file, "Lowercase letters, digits, dashes and underscores", { required: true }),
                  labelled("Group", group, "Folders, separated by /"));
    }
  }

  // Each step as the builder opened it, to mark what changed; and what a step lacks.
  const openedSteps = new Map(draft.steps.map((step) => [step.name, JSON.stringify(step)]));
  function stepProblem(step) {
    if (stepWrong(step)) return stepWrong(step);
    if (step.action === "run" && !templateOf(step.target)) return "Choose a template it runs.";
    if (step.action === "workflow" && !flowOf(step.target)) return "Choose a workflow it runs.";
    if (step.action === "switch" && !step.cases?.length) return "Name the cases it chooses between.";
    if (step.action === "approve" && !step.approvers?.length) return "Name who may approve.";
    if (step.action === "email" && !step.call?.to?.length) return "Name who it emails.";
    if (step.action === "webhook" && !/^https?:\/\/\S+/.test(step.call?.url ?? "")) return "Give the address it calls.";
    return null;
  }
  function marks() {
    return Object.fromEntries(draft.steps.map((step) => {
      const wrong = stepProblem(step);
      if (wrong) return [step.name, { kind: "problem", text: wrong }];
      return openedSteps.get(step.name) === JSON.stringify(step) ? [step.name, null] : [step.name, { kind: "changed", text: "Changed" }];
    }).filter(([, mark]) => mark));
  }

  // The marks follow edits in the step form, without drawing the graph again.
  function refreshMarks() {
    const found = marks();
    for (const node of graph.querySelectorAll("[data-step]")) markNode(node, found[node.getAttribute("data-step")]);
  }
  for (const kind of ["input", "change"]) form.addEventListener(kind, () => queueMicrotask(refreshMarks));

  // ``keepForm``: the step's form stays as it is, for a change made while typing in it.
  function drawSteps(keepForm = false) {
    hintSurvey();
    addBefore.disabled = !draft.steps.some((item) => item.name === chosen);
    if (!draft.steps.length && !draft.notes.length) {
      graph.replaceChildren(emptyState("No steps yet. Add a step to start; each new step waits for the one chosen before it.", "workflows/steps", "empty builder-empty"));
      drawForm();
      return;
    }
    drawGraph(graph, draft.steps, null, (step) => {
      chosen = step.name;
      chosenNote = chosenLine = null;
      drawSteps();
    }, chosen, {
      marks: marks(), layout: draft.layout, notes: draft.notes, pickedNote: chosenNote,
      pickedLine: chosenLine ? `${chosenLine.from}>${chosenLine.to}` : null,
      connect(from, to) {
        const target = draft.steps.find((item) => item.name === to);
        if (!target || from === to) return;
        if (waitsOn(from, to)) {
          note.hidden = false;
          setText(note, `${to} already comes before ${from}; joining them would make a loop.`);
          return;
        }
        note.hidden = true;
        target.after[from] ??= firstOutcome(draft.steps.find((item) => item.name === from));
        chosenLine = { from, to };
        chosen = chosenNote = null;
        drawSteps();
      },
      chooseLine(from, to) {
        chosenLine = { from, to };
        chosen = chosenNote = null;
        drawSteps();
      },
      move(kind, name, x, y) {
        if (kind === "step") draft.layout[name] = [x, y];
        else draft.notes.find((note) => note.name === name).at = [x, y];
        drawSteps();
      },
      chooseNote(note) {
        chosenNote = note.name;
        chosen = chosenLine = null;
        drawSteps();
      },
    });
    if (!keepForm) drawForm();
  }

  function drawNoteForm(note) {
    const text = element("textarea", "field");
    text.rows  = 6;
    text.value = note.text;
    text.addEventListener("change", () => { note.text = text.value.trim() || "Note"; drawSteps(); });
    const remove = element("button", "button", "Remove this note");
    remove.addEventListener("click", () => {
      draft.notes = draft.notes.filter((item) => item !== note);
      chosenNote = null;
      drawSteps();
    });
    form.replaceChildren(labelled("Note", text, "Notes are for people reading the workflow; they change nothing."), remove);
  }

  // Whether ``step`` waits, directly or through others, on ``other``.
  function waitsOn(step, other, seen = new Set()) {
    if (seen.has(step)) return false;
    seen.add(step);
    const found = draft.steps.find((item) => item.name === step);
    return Object.keys(found?.after ?? {}).some((before) => before === other || waitsOn(before, other, seen));
  }

  function removeLine(line) {
    const target = draft.steps.find((item) => item.name === line.to);
    if (target) delete target.after[line.from];
    chosenLine = null;
    drawSteps();
  }

  function drawLineForm(line) {
    const from = draft.steps.find((item) => item.name === line.from);
    const to   = draft.steps.find((item) => item.name === line.to);
    if (!from || !to || !(line.from in to.after)) {
      chosenLine = null;
      drawForm();
      return;
    }
    const outcomes = from.action === "switch"
      ? [...from.cases, "default"].map((item) => [item, `chooses ${item}`]).concat([["finished", "finishes"]])
      : OUTCOMES;
    const when = choice(outcomes, to.after[line.from]);
    when.addEventListener("change", () => { to.after[line.from] = when.value; drawSteps(); });
    const remove = element("button", "button", "Remove this connection");
    remove.addEventListener("click", () => removeLine(line));
    form.replaceChildren(element("p", "", `From ${line.from} to ${line.to}`),
                         labelled(`${line.to} starts when ${line.from}`, when),
                         element("p", "small muted", "Delete or Backspace removes the chosen connection."), remove);
  }

  // What {{ }} reads in a step: the workflow's answers (passwords too in a run step's answers,
  // which pass them on; never in an email or webhook), and for those the steps' states.
  function workflowNames(withPasswords = false) {
    return draft.survey.filter((question) => question.name && (withPasswords || question.type !== "password"))
      .map((question) => `workflow.${question.name}`);
  }

  function emailNames() {
    return [...workflowNames(), ...draft.steps.filter((item) => item.name)
      .flatMap((item) => [`steps.${item.name}.state`, `steps.${item.name}.route`])];
  }

  // Everything a person could set launching the template: a preset, each value the template
  // lets change (left empty, the template's default), and its survey's answers. Each may read
  // the workflow's answers, as {{ workflow.name }}; a password only that way.
  function launchParts(step, template) {
    const parts = [element("h4", "section-title", "Launch values")];
    const defaults = template.defaults ?? {};
    const keep = (name, value) => {
      if (value === undefined || value === "" || (Array.isArray(value) && !value.length)) delete step.values[name];
      else step.values[name] = value;
    };
    if (template.presets?.length) {
      const preset = choice([["", "None"], ...template.presets.map((item) => [item.slug, item.label])], step.preset ?? "");
      preset.addEventListener("change", () => { step.preset = preset.value || undefined; });
      parts.push(labelled("Preset", preset, "Its values and answers first; those set here go over them"));
    }
    const asked = new Set(template.ask);
    const names = [...workflowNames(), ...(template.survey ?? []).filter((question) => question.type !== "password")
      .map((question) => `survey.${question.name}`)];
    for (const [name, label] of [["limit", "Limit"], ["tags", "Tags"], ["skip_tags", "Skipped tags"]]) {
      if (!asked.has(name)) continue;
      const value = step.values[name];
      const fallback = Array.isArray(defaults[name]) ? defaults[name].join(", ") : defaults[name];
      if (name === "limit") {
        // The limit stays plain text: Ansible's own pattern syntax.
        const box = input(value ?? "", fallback || "Every host");
        box.addEventListener("input", () => { keep(name, box.value.trim()); });
        parts.push(labelled(label, box, "Empty: the template's"));
        attachFill(box, null, names);
        continue;
      }
      // Chips; the template's own tags are not known here, so none are offered. A tag may also be
      // one of the workflow's answers, as {{ workflow.name }}, typed or put in with { }.
      const picker = pickMany({
        options: [], chosen: Array.isArray(value) ? value : [], change: (list) => keep(name, list),
        placeholder: fallback || "The template's", label: `Add to ${label.toLowerCase()}`, free: stepTagFits,
      });
      parts.push(labelled(label, picker, "Type a tag and press Enter; empty: the template's"));
      attachFill(picker.querySelector("input"), null, names);
    }
    for (const [name, label] of [["check", "Check mode"], ["diff", "Diff"]]) {
      if (!asked.has(name)) continue;
      const pick = radios([["", `The template's (${defaults[name] ? "on" : "off"})`], ["true", "On"], ["false", "Off"]],
                          step.values[name] === undefined ? "" : String(step.values[name]),
                          (value) => keep(name, value === "" ? undefined : value === "true"), label);
      parts.push(labelled(label, pick));
    }
    if (asked.has("verbosity")) {
      const pick = choice([["", "The template's"], ...[0, 1, 2, 3, 4].map((level) => [String(level), level ? `-${"v".repeat(level)}` : "Normal"])],
                          step.values.verbosity === undefined ? "" : String(step.values.verbosity));
      pick.addEventListener("change", () => keep("verbosity", pick.value === "" ? undefined : Number(pick.value)));
      parts.push(labelled("Verbosity", pick));
    }
    if (asked.has("vars")) {
      const rows = Object.entries(step.values.vars ?? {}).map(([name, value]) => ({ name, value: showValue(value) }));
      const holder = element("div", "repo-rows");
      const sync = () => keep("vars", rows.some((row) => row.name)
        ? Object.fromEntries(rows.filter((row) => row.name).map((row) => [row.name, readValue(row.value)])) : undefined);
      const draw = () => holder.replaceChildren(...rows.map((row, index) => {
        const line  = element("div", "repo-row var-row");
        const name  = input(row.name, template.allow_vars?.[0] ?? "http_port");
        name.addEventListener("input", () => { row.name = name.value.trim(); sync(); });
        const value = input(row.value, "{{ workflow.port }}");
        value.addEventListener("input", () => { row.value = value.value; sync(); });
        const remove = element("button", "button", "Remove");
        remove.type = "button";
        remove.addEventListener("click", () => { rows.splice(index, 1); sync(); draw(); });
        line.append(labelled("Variable", name), labelled("Value", value), remove);
        attachFill(value, null, workflowNames());
        return line;
      }));
      const add = element("button", "button", "Add a variable");
      add.type = "button";
      add.addEventListener("click", () => { rows.push({ name: "", value: "" }); draw(); });
      draw();
      parts.push(element("p", "small muted", template.allow_vars?.length ? `Extra variables (only ${template.allow_vars.join(", ")})` : "Extra variables"), holder, add);
    }
    for (const question of template.survey ?? []) {
      const value = step.answers[question.name];
      const secret = question.type === "password";
      const answer = input(Array.isArray(value) ? value.join(", ") : value,
                           secret ? "{{ workflow.name }}" : question.default !== undefined && question.default !== null ? String(question.default) : "Ask the workflow: {{ workflow.name }}");
      answer.addEventListener("input", () => {
        if (answer.value) step.answers[question.name] = answer.value;
        else delete step.answers[question.name];
      });
      parts.push(labelled(`Answer: ${question.label}`, answer,
                          secret ? "A password: passed on from one of the workflow's password questions, as {{ workflow.name }}" : question.help ?? ""));
      attachFill(answer, null, workflowNames(secret));
    }
    // A workflow's answer reaches a step only where the step maps it; say how, and where to allow it.
    const example = `{{ workflow.${draft.survey.find((question) => question.name)?.name ?? "name"} }}`;
    if (parts.length === 1) {
      parts.push(element("p", "small muted", "The template lets nothing be changed at launch and asks nothing, so no workflow answer can reach it. "
        + "To pass one, allow a variable in the template: Template › Defaults › variables that may be set at launch. "
        + `Then give it ${example} here as an extra variable.`));
    } else {
      parts.push(element("p", "small muted", `A workflow answer reaches this step only where you map it: write ${example} in a launch value above `
        + "(an extra variable, say). The template must allow that value at launch."));
    }
    return parts;
  }

  function drawForm() {
    if (chosenLine) {
      drawLineForm(chosenLine);
      return;
    }
    const note = draft.notes.find((item) => item.name === chosenNote);
    if (note) {
      drawNoteForm(note);
      return;
    }
    const step = draft.steps.find((item) => item.name === chosen);
    if (!step) {
      form.replaceChildren(element("p", "small muted", draft.steps.length ? "Choose a step in the graph." : "Add a first step."));
      return;
    }
    const parts = [];
    const name = input(step.name);
    name.addEventListener("change", () => {
      const wanted = name.value.trim();
      if (!NAME.test(wanted) || draft.steps.some((item) => item !== step && item.name === wanted)) {
        name.value = step.name;
        return;
      }
      for (const other of draft.steps) {
        if (step.name in other.after) {
          other.after[wanted] = other.after[step.name];
          delete other.after[step.name];
        }
      }
      if (draft.layout[step.name]) {
        draft.layout[wanted] = draft.layout[step.name];
        delete draft.layout[step.name];
      }
      step.name = chosen = wanted;
      drawSteps();
    });
    parts.push(labelled("Step name", name, "Lowercase, digits, - and _", { required: true }));

    const does = choice(DOES, step.action);
    does.addEventListener("change", () => {
      step.action = does.value;
      step.target = does.value === "run" ? targets()[0]?.[0] ?? "" : does.value === "workflow" ? flows()[0]?.[0] ?? ""
        : does.value === "switch" ? "workflow." : "";
      step.answers = {};
      step.cases  = does.value === "switch" ? ["a", "b"] : [];
      if (does.value === "approve") step.approvers ??= [];
      if (does.value === "email" || does.value === "webhook") step.call = {};
      drawSteps();
    });
    parts.push(labelled("Does", does));

    if (step.action === "run") {
      const found = targets();
      const which = pickOne({
        options: found.map(([value]) => value), value: step.target, change: (value) => { step.target = value; drawSteps(); },
        labels: Object.fromEntries(found), placeholder: "Search the templates", label: "Template",
        none: "No templates in this project yet.",
      });
      parts.push(labelled("Template", which, "", { required: true }));
      const template = templateOf(step.target);
      if (template) parts.push(...launchParts(step, template));
    }
    if (step.action === "workflow") {
      const found = flows();
      const which = pickOne({
        options: found.map(([value]) => value), value: step.target, change: (value) => { step.target = value; step.answers = {}; drawSteps(); },
        labels: Object.fromEntries(found), placeholder: "Search the workflows", label: "Workflow",
        none: "No other workflows here yet.",
      });
      parts.push(labelled("Workflow", which, "It runs as one step, and this step ends as its run ends", { required: true }));
      // Its questions, answered here: typed, or passed on from this workflow's as {{ workflow.name }}.
      for (const question of flowOf(step.target)?.survey ?? []) {
        step.answers ??= {};
        const value  = step.answers[question.name];
        const secret = question.type === "password";
        const answer = input(Array.isArray(value) ? value.join(", ") : value ?? "",
                             secret ? "{{ workflow.name }}" : question.default !== undefined && question.default !== null ? String(question.default) : "{{ workflow.name }}");
        answer.addEventListener("input", () => {
          if (answer.value) step.answers[question.name] = answer.value;
          else delete step.answers[question.name];
        });
        parts.push(labelled(`Answer: ${question.label || question.name}`, answer,
                            secret ? "A password: passed on from one of this workflow's password questions, as {{ workflow.name }}" : question.help ?? ""));
        attachFill(answer, null, workflowNames(secret));
      }
    }
    if (step.action === "switch") {
      const expression = input(step.target, "workflow.environment");
      expression.addEventListener("change", () => { step.target = expression.value; drawSteps(); });
      // Each add or removal redraws the graph only, so the box keeps its focus for the next case.
      const cases = pickMany({
        options: [], chosen: step.cases, change: (list) => { step.cases = list; drawSteps(true); },
        placeholder: "staging, production", label: "Add a case", free: caseFits,
      });
      parts.push(labelled("Choose by", expression, "An expression, as in Ansible's when"),
                 labelled("Cases", cases, "Type a case and press Enter; default is always one too", { required: true }));
    }

    if (step.action === "email") {
      step.call ??= {};
      const to = pickPeople(organization, { chosen: step.call.to ?? [], change: (list) => { step.call.to = list; }, label: "Add a recipient" });
      const subject = input(step.call.subject ?? "", "Release {{ workflow.release }} is out");
      subject.addEventListener("input", () => { step.call.subject = subject.value; });
      const text = element("textarea", "field");
      text.rows = 4;
      text.value = step.call.text ?? "";
      text.placeholder = "The check said {{ steps.check.state }}.";
      text.addEventListener("input", () => { step.call.text = text.value; });
      parts.push(labelled("To", to, "People, groups or teams (their accounts' addresses), or addresses the organization allows", { required: true }),
                 labelled("Subject", subject, "May hold {{ workflow.name }} and {{ steps.name.state }}", { required: true }),
                 labelled("Text", text, "Never passwords: the workflow's password answers cannot be read here"));
      attachFill(subject, null, emailNames());
      attachFill(text, null, emailNames());
    }
    if (step.action === "webhook") {
      step.call ??= {};
      const url = input(step.call.url ?? "", "https://hooks.example.com/release");
      url.addEventListener("input", () => { step.call.url = url.value.trim(); });
      const method = choice([["POST", "POST"], ["PUT", "PUT"], ["PATCH", "PATCH"], ["GET", "GET"]], step.call.method ?? "POST");
      method.addEventListener("change", () => { step.call.method = method.value; });
      const credential = pickOne({
        options: tokens, value: step.call.credential ?? "", change: (value) => { step.call.credential = value || undefined; },
        placeholder: "Search the token credentials", label: "Token credential", empty: "None",
        none: "This organization has no token credentials yet.",
      });
      parts.push(labelled("Address", url, "https://; an internal host must be allowed in org.yml (outbound: hosts)", { required: true }),
                 labelled("Method", method),
                 labelled("Token credential", credential, "A token credential sent as the bearer authorization; the body is edited as text"));
    }
    if (step.action === "approve") {
      const who = pickPeople(organization, { chosen: step.approvers ?? [], change: (list) => { step.approvers = list; }, label: "Add an approver" });
      const asked = input(step.message ?? "", "Ship it to production?");
      asked.addEventListener("input", () => { step.message = asked.value; });
      // A wrong number leaves the wait unset and is remembered, so saving is refused.
      wrongs.delete(step);
      const wait = numberField(step.wait ?? "", { ...WAIT, unit: "minutes", placeholder: "For ever", label: "Waits",
                                                  change: (value) => { step.wait = value; } });
      wait.input.addEventListener("input", () => {
        const found = wait.input.validity.badInput ? "A whole number" : numberIn(wait.input.value, WAIT).problem;
        if (found) wrongs.set(step, { wait: `Waits: ${found}` });
        else wrongs.delete(step);
      });
      const late = radios([["deny", "Deny it"], ["wait", "Keep waiting"]], step.when_late ?? "deny", (value) => { step.when_late = value; }, "When nobody answers in time");
      parts.push(labelled("Who may approve", who, "People, groups or teams", { required: true }),
                 labelled("Asks", asked, "Shown on the Approvals page"),
                 labelled("Waits", wait, "Empty waits for ever"),
                 labelled("When nobody answers in time", late));
    }

    const waits = element("div", "builder-waits");
    const others = draft.steps.filter((item) => item !== step);
    for (const [before, wanted] of Object.entries(step.after)) {
      const other = draft.steps.find((item) => item.name === before);
      const outcomes = other?.action === "switch"
        ? [...other.cases, "default"].map((item) => [item, `chooses ${item}`]).concat([["finished", "finishes"]])
        : OUTCOMES;
      const row = element("div", "builder-wait");
      const what = choice(outcomes, wanted);
      what.addEventListener("change", () => { step.after[before] = what.value; drawSteps(); });
      const remove = element("button", "chip", "Remove");
      remove.type = "button";
      remove.addEventListener("click", () => { delete step.after[before]; drawSteps(); });
      row.append(element("span", "mono", before), what, remove);
      waits.append(row);
    }
    const free = others.filter((item) => !(item.name in step.after));
    if (free.length) {
      const pick = choice([["", "Wait for…"], ...free.map((item) => [item.name, item.name])], "");
      pick.addEventListener("change", () => {
        if (pick.value) step.after[pick.value] = firstOutcome(draft.steps.find((item) => item.name === pick.value));
        drawSteps();
      });
      waits.append(pick);
    }
    parts.push(labelled("Starts when", waits, Object.keys(step.after).length
      ? "Add more inputs with Wait for…; then choose the convergence" : "Nothing: it starts at once"));
    if (Object.keys(step.after).length > 1) {
      const join = radios([["all", "All: wait for every input"], ["any", "Any: start on the first input"]], step.join,
                          (value) => { step.join = value; drawSteps(); }, "Convergence");
      parts.push(labelled("Convergence", join, "How a step with several inputs starts, as in AWX"));
    }
    const when = input(step.when, "workflow.environment == 'production'");
    when.addEventListener("change", () => { step.when = when.value.trim(); drawSteps(); });
    parts.push(labelled("Only if", when, "Skipped when false. Leave empty to always run."));

    const remove = element("button", "button", "Remove this step");
    remove.addEventListener("click", async () => {
      // Steps waiting on this one would change what they wait for: say how, and offer to pass
      // on what this step waited for.
      const waiting = dependentsOf(draft.steps, step.name);
      let passOn = false;
      if (waiting.length) {
        const detail = element("div");
        const list = element("ul", "small removal-list");
        list.append(...waiting.map((item) => element("li", "", `${item.name} waits for ${step.name} ${waitsFor(item.wanted)}; `
          + (item.others.length ? `it will wait only for ${item.others.join(", ")} instead.` : "it will start at once instead."))));
        detail.append(list);
        const before = Object.entries(step.after);
        let inherit = null;
        if (before.length) {
          inherit = element("input");
          inherit.type = "checkbox";
          inherit.checked = true;
          const label = element("label", "small");
          label.append(inherit, ` Make ${waiting.length === 1 ? "it" : "them"} wait for what ${step.name} waited for instead: `
            + before.map(([name, wanted]) => `${name} ${waitsFor(wanted)}`).join(", "));
          detail.append(label);
        }
        if (!await confirmAction(`Remove ${step.name}?`, detail, "Remove the step", "Keep it")) return;
        passOn = Boolean(inherit?.checked);
      }
      draft.steps = withoutStep(draft.steps, step.name, passOn);
      delete draft.layout[step.name];
      chosen = draft.steps[0]?.name ?? null;
      drawSteps();
    });
    parts.push(remove);
    form.replaceChildren(...parts);
  }

  const newStep = () => {
    let number = draft.steps.length + 1;
    while (draft.steps.some((item) => item.name === `step-${number}`)) number += 1;
    return { name: `step-${number}`, action: "run", target: targets()[0]?.[0] ?? "", after: {}, join: "all", when: "",
             cases: [], values: {}, answers: {} };
  };
  add.addEventListener("click", () => {
    const last  = draft.steps.find((item) => item.name === chosen);
    const fresh = newStep();
    if (last) fresh.after[last.name] = firstOutcome(last);
    draft.steps.push(fresh);
    chosen = fresh.name;
    drawSteps();
  });
  // The new step goes above the chosen one (where that was dragged to, one row up).
  addBefore.addEventListener("click", () => {
    const fresh  = newStep();
    const before = chosen;
    const at     = draft.layout[before];
    draft.steps  = withStepBefore(draft.steps, before, fresh);
    if (at) draft.layout[fresh.name] = [at[0], Math.max(12, at[1] - 100)];
    chosen = fresh.name;
    drawSteps();
  });
  quit.addEventListener("click", () => done(false));
  addNote.addEventListener("click", () => {
    let number = draft.notes.length + 1;
    while (draft.notes.some((item) => item.name === `note-${number}`)) number += 1;
    draft.notes.push({ name: `note-${number}`, text: "A note for whoever reads this next.", at: null });
    chosenNote = `note-${number}`;
    chosen = null;
    drawSteps();
  });
  tidy.addEventListener("click", () => {
    draft.layout = {};
    for (const note of draft.notes) note.at = null;
    drawSteps();
  });

  // The same file as text: what the builder writes, or the file as it is.
  const path = () => (draft.file ? draft.file
    : ["orgs", organization, "projects", draft.project, "workflows", ...draft.group, `${draft.slug}.yml`].join("/"));

  // `direct` saves at once when nothing stands in the way (Save); without it the change is shown first.
  async function openCode(fromBuilder, direct = false) {
    note.hidden = true;
    if (!workflow && !draft.project) {
      note.hidden = false;
      setText(note, "Make a project first: a workflow belongs to one.");
      return;
    }
    if (!workflow && !fromBuilder) {
      // The example, with this workflow's name and its project's first template put in.
      openExample(container, organization, {
        kind: "workflow", name: SLUG.test(draft.slug) ? draft.slug : "",
        place: (name) => ["orgs", organization, "projects", draft.project, "workflows", ...draft.group, `${name}.yml`].join("/"),
        top: { name: draft.name }, anywhere: { run: targets()[0]?.[0] }, done,
      });
      return;
    }
    if (!workflow && !SLUG.test(draft.slug)) {
      note.hidden = false;
      setText(note, "Give the workflow a file name of lowercase letters, digits, dashes and underscores.");
      pointAt(container.querySelector(".folder-name-box:not(:disabled)"));
      return;
    }
    const place    = path();
    const response = await fetch(inOrganization(`api/config/file?path=${encodeURIComponent(place)}`, organization));
    // A workflow not saved yet has no file: the editor creates it.
    const file = response.ok ? await response.json() : { text: "", base: "" };
    openEditor(container, organization, { ...file, path: place }, done,
               fromBuilder ? workflowYaml(finished()) : null, (parsed) => reopen(parsed),
               { review: fromBuilder, direct });
  }


  // A workflow split into a .d folder is saved piece by piece: its own file, one file per
  // step (new steps get new files, removed steps' files go), all checked and saved together.
  async function reviewSplit(direct = false) {
    note.hidden = true;
    const folder = draft.file.replace(/workflow\.ya?ml$/, "");
    const steps  = new Map((await piecesIn(organization, folder, "steps.d")).map((path) => [pieceName(path), path]));
    const asked  = new Map((await piecesIn(organization, folder, "survey.d")).map((path) => [pieceName(path), path]));
    const kept   = new Map((await piecesIn(organization, folder, "presets.d")).map((path) => [pieceName(path), path]));
    const pieces = { survey: new Set(asked.keys()), presets: new Set(kept.keys()) };
    const whole  = finished();
    // The workflow's own file is rewritten only when something in it changed.
    const own = (item) => JSON.stringify([item.name, item.description, Boolean(item.require_limit), item.layout ?? {}, item.notes ?? [],
      item.survey.filter((question) => !asked.has(question.name)).map(questionYaml),
      item.presets.filter((preset) => !kept.has(preset.slug)).map(presetYaml)]);
    const wanted = new Map(own(whole) === own(workflow) ? [] : [[draft.file, headYaml(whole, pieces)]]);
    for (const step of draft.steps) {
      wanted.set(steps.get(step.name) ?? `${folder}steps.d/${step.name}.yml`, `${toYaml(stepYaml(step))}\n`);
    }
    for (const question of whole.survey) {
      if (asked.has(question.name)) wanted.set(asked.get(question.name), `${toYaml(questionYaml(question))}\n`);
    }
    for (const preset of whole.presets) {
      if (kept.has(preset.slug)) wanted.set(kept.get(preset.slug), `${toYaml(presetYaml(preset))}\n`);
    }
    const gone = (pieceMap, names) => [...pieceMap].filter(([name]) => !names.includes(name)).map(([, path]) => path);
    const removed = [...gone(steps, draft.steps.map((step) => step.name)),
                     ...gone(asked, whole.survey.map((question) => question.name)),
                     ...gone(kept, whole.presets.map((preset) => preset.slug))];
    await reviewFiles(container, organization, {
      wanted, removed, focus: draft.file, done, direct,
      back: () => openBuilder(container, organization, draft, templates, projects, done),
      textAddress: `config.html${inOrganization("", organization)}#${encodeURIComponent(draft.file)}`,
    });
  }

  const saveForm = (direct) => {
    const problem = formProblem();
    if (problem) {
      note.hidden = false;
      setText(note, problem);
      return;
    }
    if (draft.split) reviewSplit(direct);
    else openCode(true, direct);
  };
  save.addEventListener("click", () => saveForm(true));
  look.addEventListener("click", () => saveForm(false));
  code.addEventListener("click", () => {
    if (draft.split) location.href = `config.html${inOrganization("", organization)}#${encodeURIComponent(draft.file)}`;
    else openCode(false);
  });

  // Keys, unless typing in a field: Delete or Backspace removes the chosen connection or step;
  // A adds a step after the chosen one; N adds a note.
  container.addEventListener("keydown", (event) => {
    if (event.target.closest("input, textarea, select, .cm-editor") || event.ctrlKey || event.metaKey || event.altKey) return;
    if (["Delete", "Backspace"].includes(event.key)) {
      if (chosenLine) {
        event.preventDefault();
        removeLine(chosenLine);
      } else if (chosen) {
        const remove = [...form.querySelectorAll("button")].find((button) => button.textContent === "Remove this step");
        if (remove) {
          event.preventDefault();
          remove.click();
        }
      }
    } else if (event.key.toLowerCase() === "a") {
      event.preventDefault();
      add.click();
    } else if (event.key.toLowerCase() === "n") {
      event.preventDefault();
      addNote.click();
    }
  });

  drawHead();
  drawSteps();
}
