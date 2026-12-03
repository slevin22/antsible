// Building a workflow in the GUI: steps added, joined and changed with forms and a live graph.
// The builder only writes the workflow's file: "Review and save" turns the steps into YAML and
// opens it in the config editor, which checks it, shows the change and saves it.

// =============================================================================
// Imports
// =============================================================================

import { element, setText }     from "./dom.js";
import { colourLines, lineDiff, openEditor } from "./editor.js";
import { drawGraph }            from "./graph.js";
import { inOrganization }       from "./orgs.js";
import { send }                 from "./session.js";
import { toYaml }               from "./yamlout.js";


// =============================================================================
// Constants
// =============================================================================

const DOES     = [["run", "Run a template"], ["sync", "Sync the project"], ["switch", "Choose a branch"]];
const OUTCOMES = [["succeeded", "succeeds"], ["failed", "fails"], ["finished", "finishes either way"]];
const NAME     = /^[a-z0-9][a-z0-9_-]{0,40}$/;
const SLUG     = /^[a-z0-9][a-z0-9-]{0,62}$/;


// =============================================================================
// Helpers
// =============================================================================

function labelled(text, control, help = "") {
  const label = element("label", "form-field");
  label.append(element("span", "name", text), control);
  if (help) label.append(element("span", "help", help));
  return label;
}

function input(value, placeholder = "") {
  const box = element("input", "field");
  box.value = value ?? "";
  box.placeholder = placeholder;
  box.spellcheck = false;
  return box;
}

function choice(options, value) {
  const box = element("select", "field");
  box.append(...options.map(([key, text]) => {
    const option = element("option", "", text);
    option.value = key;
    return option;
  }));
  box.value = value;
  return box;
}

function questionYaml(question) {
  const out = { label: question.label !== question.name ? question.label : "", help: question.help,
                type: question.type, options: question.options ?? undefined, default: question.default ?? undefined,
                required: question.required || undefined, required_when: question.required_when,
                min: question.min ?? undefined, max: question.max ?? undefined,
                pattern: question.pattern };
  return Object.fromEntries(Object.entries(out).filter(([, value]) => value !== undefined && value !== ""));
}

function stepYaml(step) {
  const out = {};
  if (step.action === "run") out.run = step.target;
  if (step.action === "sync") out.sync = "project";
  if (step.action === "switch") {
    out.switch = step.target;
    out.cases  = step.cases;
  }
  const after = Object.entries(step.after);
  if (after.length) out.after = after.every(([, wanted]) => wanted === "succeeded") && after.length === 1
    ? after[0][0] : step.after;
  if (step.join === "any") out.join = "any";
  if (step.when) out.when = step.when;
  if (step.action === "run") Object.assign(out, step.values, { answers: step.answers });
  return out;
}

// The workflow's own file in a .d folder: everything but its steps, and leaving out survey
// questions and presets that live in pieces of their own.
function headYaml(workflow, pieces) {
  return `${toYaml({
    name: workflow.name, description: workflow.description,
    survey: Object.fromEntries(workflow.survey.filter((question) => !pieces.survey.has(question.name))
      .map((question) => [question.name, questionYaml(question)])),
    presets: Object.fromEntries(workflow.presets.filter((preset) => !pieces.presets.has(preset.slug))
      .map((preset) => [preset.slug, { label: preset.label, answers: preset.answers }])),
    layout: Object.fromEntries(Object.entries(workflow.layout ?? {})
      .filter(([name]) => workflow.steps.some((step) => step.name === name))),
    notes: Object.fromEntries((workflow.notes ?? []).map((note) => [note.name, note.at ? { text: note.text, at: note.at } : { text: note.text }])),
  })}\n`;
}

// What a new connection from ``from`` waits for: a switch's first case, or success.
function firstOutcome(from) {
  return from?.action === "switch" ? from.cases[0] ?? "default" : "succeeded";
}

// A piece's name, as the server reads it: the file name less any leading order number.
const pieceName = (path) => path.split("/").pop().replace(/\.ya?ml$/, "").replace(/^\d+[-_ ]/, "");

// The workflow as the text of its file.
export function workflowYaml(workflow) {
  return `${toYaml({
    name: workflow.name, description: workflow.description,
    survey: Object.fromEntries(workflow.survey.map((question) => [question.name, questionYaml(question)])),
    presets: Object.fromEntries(workflow.presets.map((preset) => [preset.slug, { label: preset.label, answers: preset.answers }])),
    steps: Object.fromEntries(workflow.steps.map((step) => [step.name, stepYaml(step)])),
    layout: Object.fromEntries(Object.entries(workflow.layout ?? {})
      .filter(([name]) => workflow.steps.some((step) => step.name === name))),
    notes: Object.fromEntries((workflow.notes ?? []).map((note) => [note.name, note.at ? { text: note.text, at: note.at } : { text: note.text }])),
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
    group: [], survey: [], presets: [], steps: [], file: "",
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
  const addNote = element("button", "button", "Add a note");
  const tidy  = element("button", "button", "Tidy up");
  tidy.title  = "Forget where steps were dragged, and lay them out again";
  const save  = element("button", "button-primary", "Review and save");
  const code  = element("button", "button", "Edit the code");
  const quit  = element("button", "button", "Cancel");
  const actions = element("div", "form-actions");
  actions.append(add, addNote, tidy, save, code, quit);
  code.hidden = !workflow;
  const body = element("div", "builder-body");
  body.append(graph, form);
  container.replaceChildren(head, body, note, actions);

  // Templates a step may run, the workflow's own project's first.
  const targets = () => templates.filter((item) => item.kind !== "workflow")
    .sort((a, b) => Number(b.project === draft.project) - Number(a.project === draft.project))
    .map((item) => [item.project === draft.project ? item.slug : `${item.project}/${item.slug}`,
                    `${item.name}${item.project === draft.project ? "" : ` (${item.project_name})`}`]);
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
    head.replaceChildren(labelled("Name", name), labelled("Description", about));
    if (!workflow) {
      const project = choice(projects.map((item) => [item.slug, item.name]), draft.project);
      project.addEventListener("change", () => { draft.project = project.value; });
      const file = input(draft.slug, "release");
      file.addEventListener("input", () => { draft.slug = file.value.trim(); });
      head.append(labelled("Project", project), labelled("File name", file, "Lowercase letters, digits and dashes"),
                  labelled("Group", group, "Folders, separated by /"));
    }
  }

  function drawSteps() {
    if (!draft.steps.length && !draft.notes.length) {
      graph.replaceChildren(element("p", "empty builder-empty", "No steps yet. Add a step to start; each new step waits for the one chosen before it."));
      drawForm();
      return;
    }
    drawGraph(graph, draft.steps, null, (step) => {
      chosen = step.name;
      chosenNote = chosenLine = null;
      drawSteps();
    }, chosen, {
      layout: draft.layout, notes: draft.notes, pickedNote: chosenNote,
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
    drawForm();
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
    parts.push(labelled("Step name", name, "Lowercase, digits, - and _"));

    const does = choice(DOES, step.action);
    does.addEventListener("change", () => {
      step.action = does.value;
      step.target = does.value === "run" ? targets()[0]?.[0] ?? "" : does.value === "switch" ? "workflow." : "";
      step.cases  = does.value === "switch" ? ["a", "b"] : [];
      drawSteps();
    });
    parts.push(labelled("Does", does));

    if (step.action === "run") {
      const which = choice(targets(), step.target);
      which.addEventListener("change", () => { step.target = which.value; drawSteps(); });
      parts.push(labelled("Template", which));
      const template = templateOf(step.target);
      if (template?.ask.includes("limit")) {
        const limit = input(step.values.limit, "Every host");
        limit.addEventListener("input", () => { step.values.limit = limit.value; if (!limit.value) delete step.values.limit; });
        parts.push(labelled("Limit", limit));
      }
      for (const question of template?.survey ?? []) {
        if (question.type === "password") continue;
        const value = step.answers[question.name];
        const answer = input(Array.isArray(value) ? value.join(", ") : value, "Ask the workflow: {{ workflow.name }}");
        answer.addEventListener("input", () => {
          if (answer.value) step.answers[question.name] = answer.value;
          else delete step.answers[question.name];
        });
        parts.push(labelled(`Answer: ${question.label}`, answer));
      }
    }
    if (step.action === "switch") {
      const expression = input(step.target, "workflow.environment");
      expression.addEventListener("change", () => { step.target = expression.value; drawSteps(); });
      const cases = input(step.cases.join(", "), "staging, production");
      cases.addEventListener("change", () => {
        step.cases = cases.value.split(",").map((item) => item.trim()).filter(Boolean);
        drawSteps();
      });
      parts.push(labelled("Choose by", expression, "An expression, as in Ansible's when"),
                 labelled("Cases", cases, "Separated by commas; default is always one too"));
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
      const join = choice([["all", "All: wait for every input"], ["any", "Any: start on the first input"]], step.join);
      join.addEventListener("change", () => { step.join = join.value; drawSteps(); });
      parts.push(labelled("Convergence", join, "How a step with several inputs starts, as in AWX"));
    }
    const when = input(step.when, "workflow.environment == 'production'");
    when.addEventListener("change", () => { step.when = when.value.trim(); drawSteps(); });
    parts.push(labelled("Only if", when, "Skipped when false. Leave empty to always run."));

    const remove = element("button", "button", "Remove this step");
    remove.addEventListener("click", () => {
      draft.steps = draft.steps.filter((item) => item !== step);
      for (const other of draft.steps) delete other.after[step.name];
      delete draft.layout[step.name];
      chosen = draft.steps[0]?.name ?? null;
      drawSteps();
    });
    parts.push(remove);
    form.replaceChildren(...parts);
  }

  add.addEventListener("click", () => {
    let number = draft.steps.length + 1;
    while (draft.steps.some((item) => item.name === `step-${number}`)) number += 1;
    const last = draft.steps.find((item) => item.name === chosen);
    draft.steps.push({ name: `step-${number}`, action: "run", target: targets()[0]?.[0] ?? "",
                       after: last ? { [last.name]: firstOutcome(last) } : {}, join: "all", when: "",
                       cases: [], values: {}, answers: {} });
    chosen = `step-${number}`;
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

  async function openCode(fromBuilder) {
    note.hidden = true;
    if (!workflow && (!SLUG.test(draft.slug) || !draft.project)) {
      note.hidden = false;
      setText(note, "Give the workflow a project and a file name of lowercase letters, digits and dashes.");
      return;
    }
    const place    = path();
    const response = await fetch(inOrganization(`api/config/file?path=${encodeURIComponent(place)}`, organization));
    // A workflow not saved yet has no file: the editor creates it.
    const file = response.ok ? await response.json() : { text: "", base: "" };
    openEditor(container, organization, { ...file, path: place }, done,
               fromBuilder ? workflowYaml(draft) : null, (parsed) => reopen(parsed));
  }


  // A workflow split into a .d folder is saved piece by piece: its own file, one file per
  // step (new steps get new files, removed steps' files go), all checked and saved together.
  async function readFile(path) {
    const response = await fetch(inOrganization(`api/config/file?path=${encodeURIComponent(path)}`, organization));
    return response.ok ? response.json() : null;
  }

  async function splitChanges() {
    const folder = draft.file.replace(/workflow\.ya?ml$/, "");
    const listing = await fetch(inOrganization("api/config", organization)).then((reply) => reply.json());
    const inside = (part) => listing.files.map((item) => item.path)
      .filter((path) => path.startsWith(`${folder}${part}/`) && !path.slice(folder.length + part.length + 1).includes("/"));
    const steps  = new Map(inside("steps.d").map((path) => [pieceName(path), path]));
    const pieces = { survey: new Set(inside("survey.d").map(pieceName)), presets: new Set(inside("presets.d").map(pieceName)) };
    // The workflow's own file is rewritten only when something in it changed.
    const own = (item) => JSON.stringify([item.name, item.description, item.layout ?? {}, item.notes ?? []]);
    const wanted = new Map(own(draft) === own(workflow) ? [] : [[draft.file, headYaml(draft, pieces)]]);
    for (const step of draft.steps) {
      wanted.set(steps.get(step.name) ?? `${folder}steps.d/${step.name}.yml`, `${toYaml(stepYaml(step))}\n`);
    }
    const files = [], remove = [], shown = [];
    for (const [path, text] of wanted) {
      const current = await readFile(path);
      if (current?.text === text) continue;
      files.push({ path, text, base: current?.base ?? "" });
      shown.push({ path, before: current?.text ?? "", after: text });
    }
    for (const [name, path] of steps) {
      if (draft.steps.some((step) => step.name === name)) continue;
      const current = await readFile(path);
      remove.push({ path, base: current?.base ?? "" });
      shown.push({ path, before: current?.text ?? "", after: "" });
    }
    return { files, remove, shown };
  }

  async function reviewSplit() {
    note.hidden = true;
    const { files, remove, shown } = await splitChanges();
    const status = element("p", "small muted", "Checking…");
    const list   = element("div", "split-review");
    for (const item of shown) {
      const block = element("section", "split-file");
      const kind  = item.after ? (item.before ? "changes" : "new") : "removed";
      const head  = element("h3");
      head.append(element("span", `tag ${kind}`, { changes: "Changes", new: "New", removed: "Removed" }[kind]),
                  element("span", "", item.path.replace(/^orgs\/[^/]+\/projects\//, "")));
      head.title = item.path;
      const lines = lineDiff(item.before, item.after).filter((line) => line.text !== "" || line.kind !== "same");
      block.append(head, ...lines.map((line) => {
        const row = element("div", `diff-line ${line.kind}`, { added: "+ ", removed: "- ", same: "  ", note: "" }[line.kind]);
        row.append(...(line.kind === "note" ? [line.text] : colourLines(line.text)));
        return row;
      }));
      list.append(block);
    }
    const confirm = element("button", "button-primary", "Save these changes");
    const back    = element("button", "button", "Back to the builder");
    const text    = element("a", "button", "Edit the files as text");
    text.href     = `config.html${inOrganization("", organization)}#${encodeURIComponent(draft.file)}`;
    const actions = element("div", "form-actions");
    actions.append(confirm, back, text);
    const problems = element("div", "editor-problems");
    container.replaceChildren(status, list, problems, actions);
    back.addEventListener("click", () => openBuilder(container, organization, draft, templates, projects, done));
    if (!files.length && !remove.length) {
      status.textContent = "Nothing has changed.";
      confirm.disabled = true;
      return;
    }
    const checked = await send("api/config/check-many", { org: organization, files, remove, focus: draft.file });
    const found = checked.ok ? checked.body.problems : [{ file: "", line: 0, message: checked.body.error ?? "It could not be checked." }];
    status.textContent = found.length ? `${found.length} problem${found.length === 1 ? "" : "s"}; it would not be saved.`
                                      : `${shown.length} file${shown.length === 1 ? "" : "s"} change. Antsible would load this.`;
    status.className = `small ${found.length ? "failed" : "muted"}`;
    problems.replaceChildren(...found.map((item) => element("div", "code-problem", `${item.file}, line ${item.line}: ${item.message}`)));
    confirm.disabled = Boolean(found.length);
    confirm.addEventListener("click", async () => {
      confirm.disabled = true;
      const saved = await send("api/config/save-many", { org: organization, files, remove });
      if (saved.ok) {
        done(true);
        return;
      }
      confirm.disabled = false;
      status.textContent = saved.body.error ?? `The server said ${saved.status}.`;
      status.className = "small failed";
    });
  }

  save.addEventListener("click", () => (draft.split ? reviewSplit() : openCode(true)));
  code.addEventListener("click", () => {
    if (draft.split) location.href = `config.html${inOrganization("", organization)}#${encodeURIComponent(draft.file)}`;
    else openCode(false);
  });

  // Delete or Backspace removes the chosen connection, unless typing in a field.
  container.addEventListener("keydown", (event) => {
    if (!chosenLine || !["Delete", "Backspace"].includes(event.key)) return;
    if (event.target.closest("input, textarea, select")) return;
    event.preventDefault();
    removeLine(chosenLine);
  });

  drawHead();
  drawSteps();
}
