// Making or changing a template in the GUI, a step at a time as in AWX: what it runs, its
// defaults, its credentials, what may be changed at launch, and its survey. The form only writes the
// template's file (or, for a template split into a .d folder, its pieces): "Save"
// saves it, and "Review the change" shows the change, checked against the whole config, before anything is saved.

// =============================================================================
// Imports
// =============================================================================

import { element, setText }                                         from "./dom.js";
import { backBar, choice, folderFollows, folderName, folderNameFrom, input, labelled, numberField, numberIn, pointAtMissing, radios, suggest } from "./forms.js";
import { openEditor }                                               from "./editor.js";
import { pieceName, piecesIn, reviewFiles }                         from "./filereview.js";
import { openExample }                                              from "./examples.js";
import { attachFill }                                               from "./fillpreview.js";
import { inOrganization, readOrganizations }                        from "./orgs.js";
import { pickMany, pickOne }                                         from "./pickmany.js";
import { pickPeople }                                               from "./principals.js";
import { drawPresetEditor, presetYaml, presetsProblem, tagFits }   from "./preseteditor.js";
import { drawSurveyEditor, questionYaml, surveyProblem }            from "./surveyeditor.js";
import { webhookFields, webhookYaml }                               from "./webhookfields.js";
import { toYaml }                                                   from "./yamlout.js";


// =============================================================================
// Constants
// =============================================================================

const SLUG  = /^[a-z0-9][a-z0-9_-]{0,62}$/;
// A variable's name as the server accepts it (config/kinds.py VARIABLE).
const VARIABLE = /^[A-Za-z_][A-Za-z0-9_]{0,62}$/;
// The template's number settings as the server accepts them (config/survey.py).
const LIMITS = { forks: { min: 1, max: 500 }, time_limit: { min: 1, max: 10080 } };
const NUMBER_NAMES = { forks: "Forks", time_limit: "Time limit" };
const ASK   = [["limit", "Limit"], ["tags", "Tags"], ["skip_tags", "Skipped tags"], ["check", "Check mode"],
               ["diff", "Diff"], ["verbosity", "Verbosity"], ["vars", "Extra variables"],
               ["inventories", "Inventories"], ["credentials", "Credentials"]];
const STEPS = [["runs", "What it runs"], ["defaults", "Defaults"], ["access", "Credentials"],
               ["survey", "Survey"], ["presets", "Presets"]];
// The settings a template may leave out to follow the server's template defaults (instance.yml),
// and Antsible's own after that: each where the draft keeps it. Left out, the draft holds null.
export const DEFAULTABLE = { forks: "", become: "", strategy: "", time_limit: "",
                             check: "defaults", diff: "defaults", verbosity: "defaults" };
const BUILT_IN = { forks: 5, become: false, strategy: "", time_limit: null, check: false, diff: false, verbosity: 0 };


// =============================================================================
// Helpers
// =============================================================================

// Why a number setting cannot be saved, as a sentence naming it, or "": ``typed`` holds what
// each box held when last typed in (a letter in a number box as "e").
export function numberProblem(typed) {
  for (const key of Object.keys(LIMITS)) {
    if (!(key in typed)) continue;
    const found = numberIn(typed[key], LIMITS[key]).problem;
    if (found) return `${NUMBER_NAMES[key]}: ${found}`;
  }
  return "";
}

// A variable's value as typed: true, false, numbers and JSON lists or mappings are read as
// such; anything else is text.
export function readValue(text) {
  const trimmed = text.trim();
  if (trimmed === "true" || trimmed === "false") return trimmed === "true";
  if (trimmed !== "" && !Number.isNaN(Number(trimmed))) return Number(trimmed);
  if (/^[[{]/.test(trimmed)) {
    try { return JSON.parse(trimmed); } catch { /* text */ }
  }
  return text;
}

// A draft whose template file sets only ``own`` of the settings above: the others become null,
// so the form shows them empty and saving does not write the default into the file.
export function leaveOutDefaults(draft, own) {
  for (const [name, where] of Object.entries(DEFAULTABLE)) {
    // A template's own "no time limit" (time_limit: none) reads as null too; keep it apart.
    if (name === "time_limit" && own.includes(name) && !isSet(draft.time_limit)) draft.time_limit = "none";
    if (own.includes(name)) continue;
    if (where) draft[where][name] = null;
    else draft[name] = null;
  }
  return draft;
}

// What a setting left out gets, in words for a placeholder: "Server default: 10", or Antsible's
// own. ``fallbacks`` is api/orgs' template_defaults.
export function defaultWords(name, fallbacks) {
  const found = fallbacks?.[name] ?? { value: BUILT_IN[name], server: false };
  const value = found.value;
  const text = value === null || value === undefined || value === "" ? { strategy: "Ansible's (linear)", time_limit: "None" }[name] ?? "None"
    : typeof value === "boolean" ? (value ? "On" : "Off")
    : name === "verbosity" ? (value ? "-" + "v".repeat(value) : "Normal") : String(value);
  return `${found.server ? "Server default" : "Default"}: ${text}`;
}

const isSet = (value) => value !== null && value !== undefined && value !== "";

export function showValue(value) {
  return value !== null && typeof value === "object" ? JSON.stringify(value) : String(value ?? "");
}

// The template as the text of its file. ``pieces`` names survey questions and presets kept in
// files of their own, which the file leaves out.
export function templateYaml(template, pieces = { survey: new Set(), presets: new Set() }) {
  const defaults = template.defaults;
  return `${toYaml({
    name: template.name, description: template.description,
    playbook: template.playbook,
    repository: template.repository && template.repository !== "main" ? template.repository : undefined,
    inventory: template.inventories?.length ? undefined : template.inventory,
    inventories: template.inventories?.length ? template.inventories : undefined,
    limit: defaults.limit || undefined,
    // Written only when on: every run then needs a limit.
    require_limit: template.require_limit ? true : undefined,
    tags: defaults.tags.length ? defaults.tags : undefined,
    skip_tags: defaults.skip_tags.length ? defaults.skip_tags : undefined,
    // Written only when set: left out, the server's template default (or Antsible's) applies.
    check: isSet(defaults.check) ? defaults.check : undefined,
    diff: isSet(defaults.diff) ? defaults.diff : undefined,
    verbosity: isSet(defaults.verbosity) ? defaults.verbosity : undefined,
    forks: isSet(template.forks) ? template.forks : undefined,
    strategy: isSet(template.strategy) ? template.strategy : undefined,
    time_limit: isSet(template.time_limit) ? template.time_limit : undefined,
    notify: template.notify?.to?.length ? { when: template.notify.when && template.notify.when !== "failure" ? template.notify.when : undefined,
                                            to: template.notify.to } : undefined,
    webhook: webhookYaml(template.webhook),
    become: isSet(template.become) ? template.become : undefined,
    credentials: template.credentials.length ? template.credentials : undefined,
    ask: template.ask.length ? template.ask : undefined,
    allow_vars: template.allow_vars.length ? template.allow_vars : undefined,
    vars: Object.keys(defaults.vars).length ? defaults.vars : undefined,
    survey: Object.fromEntries(template.survey.filter((question) => !pieces.survey.has(question.name))
      .map((question) => [question.name, questionYaml(question)])),
    presets: Object.fromEntries(template.presets.filter((preset) => !pieces.presets.has(preset.slug))
      .map((preset) => [preset.slug, presetYaml(preset)])),
  })}\n`;
}


// =============================================================================
// Core logic
// =============================================================================

// Open the form in ``container`` for ``template`` (its view from the server), or a new one when
// it is null. ``projects`` are those it may go in; ``groups`` the groups each project has.
// ``done(saved, key)`` closes it.
// ``start`` opens it at a step, and ``extra`` adds a new preset (from Launch's "Save as preset").
// ``fill`` starts a new template with some fields already chosen (a project's playbook, say).
export function openTemplateForm(container, organization, template, projects, groups, done, { start = 0, extra = null, fill = null } = {}) {
  const draft = structuredClone(template ?? {
    project: projects[0]?.slug ?? "", slug: "", name: "", description: "", group: [],
    playbook: "", repository: "", inventory: "", inventories: [], forks: null, become: null, strategy: null, time_limit: null, require_limit: false,
    credentials: [], ask: [], allow_vars: [], survey: [], presets: [], file: "",
    defaults: { limit: "", tags: [], skip_tags: [], check: null, diff: null, verbosity: null, vars: {} },
    ...fill,
  });
  // A template from the server: what its file leaves out shows empty, following the defaults.
  // Once only: the form reopens with its own draft, which no longer says.
  if (Array.isArray(draft.own)) {
    leaveOutDefaults(draft, draft.own);
    delete draft.own;
  }
  // What settings left out get, for the boxes' placeholders, once read.
  let fallbacks = null;
  readOrganizations().then((orgs) => {
    fallbacks = orgs.template_defaults ?? null;
    if (step === 1 && body.isConnected) draw();
  }).catch(() => {});
  draft.survey = draft.survey.map((question) => ({ ...question, label: question.label === question.name ? "" : question.label }));
  if (extra) draft.presets.push(extra);
  const split = /\/template\.ya?ml$/.test(draft.file);
  let step = start;
  let project = null;
  let credentials = [];
  let named = [];
  draft.inventories ??= [];
  // What the number boxes held when last typed in, by setting: a wrong number leaves the draft
  // unset, so this is how it is remembered across steps and refused on save.
  const typed = {};

  const steps = element("ol", "wizard-steps");
  const body  = element("div", "wizard-body");
  const note  = element("p", "small failed");
  note.hidden = true;
  const back  = element("button", "button", "Back");
  const next  = element("button", "button-primary", "Next");
  const save  = element("button", "button", "Save");
  const look  = element("button", "button", "Review the change");
  const text  = element("button", "button", "Edit as text");
  if (split) text.title = "Open the template's files in the code editor instead of the form";
  if (!template) text.textContent = "Start from an example";
  const quit  = element("button", "button", "Cancel");
  for (const button of [back, next, save, look, text, quit]) button.type = "button";
  const actions = element("div", "form-actions");
  actions.append(back, next, save, look, text, quit);
  container.replaceChildren(backBar(() => done(false), "Leave without saving", template ? `‹ ${template.name}` : "‹ Launch"), steps, body, note, actions);
  // The markers follow every change made in the form.
  for (const kind of ["input", "change", "click"]) body.addEventListener(kind, () => queueMicrotask(markSteps));

  async function readProject() {
    const [found, held] = await Promise.all([
      fetch(inOrganization(`api/project?slug=${encodeURIComponent(draft.project)}`, organization))
        .then((reply) => (reply.ok ? reply.json() : null)).catch(() => null),
      credentials.length ? null : fetch(inOrganization("api/credentials", organization))
        .then((reply) => (reply.ok ? reply.json() : { credentials: [] })).catch(() => ({ credentials: [] })),
      named.length ? null : fetch(inOrganization("api/inventories", organization))
        .then((reply) => (reply.ok ? reply.json() : { inventories: [] })).catch(() => ({ inventories: [] })),
    ]).then(([a, b, c]) => { if (c) named = c.inventories; return [a, b]; });
    project = found;
    if (held) credentials = held.credentials.map((credential) => credential.name);
  }

  // What each step holds, to tell which steps changed since the form opened.
  const parts = () => [
    [draft.name, draft.description, draft.project, draft.slug, draft.group, draft.playbook, draft.repository, draft.inventory, draft.inventories],
    [draft.defaults, draft.require_limit, draft.forks, draft.strategy, draft.time_limit, draft.become, draft.notify, draft.webhook, draft.ask, draft.allow_vars],
    [draft.credentials], [draft.survey], [draft.presets]].map((part) => JSON.stringify(part));
  const opened = parts();

  // A template that needs a limit must give one, or ask for it at launch (the server says the same).
  function limitProblem() {
    return draft.require_limit && !draft.defaults.limit.trim() && !draft.ask.includes("limit")
      ? "A limit is required, so give one here or tick “Add to survey” beside it to ask at launch." : "";
  }

  // Each step's problem, if it has one.
  function problems() {
    const found = [null, null, null, null, null];
    if (!draft.name.trim()) found[0] = "Give the template a name.";
    else if (!template && !SLUG.test(draft.slug)) found[0] = "Give the template a file name.";
    else if (!draft.playbook) found[0] = "Choose the playbook it runs.";
    found[1] = numberProblem(typed) || limitProblem() || null;
    found[3] = surveyProblem(draft.survey) || null;
    found[4] = presetsProblem(draft.presets) || null;
    return found;
  }

  // A red dot for a step with a problem, a plain one for a step that changed.
  function markSteps() {
    const now = parts();
    const wrong = problems();
    steps.querySelectorAll(".wizard-step").forEach((button, index) => {
      button.querySelector(".step-mark")?.remove();
      const kind = wrong[index] ? "problem" : now[index] !== opened[index] ? "changed" : "";
      if (!kind) return;
      const mark = element("span", `step-mark ${kind}`);
      mark.title = wrong[index] ?? "Changed";
      mark.setAttribute("aria-label", wrong[index] ? `Problem: ${wrong[index]}` : "Changed");
      button.append(mark);
    });
  }

  function drawSteps() {
    steps.replaceChildren(...STEPS.map(([, title], index) => {
      const item = element("li", "", "");
      const button = element("button", "wizard-step", `${index + 1}. ${title}`);
      button.type = "button";
      button.title = `Go to step ${index + 1}: ${title}`;
      button.setAttribute("aria-current", String(index === step));
      button.addEventListener("click", () => { step = index; draw(); });
      item.append(button);
      return item;
    }));
    markSteps();
    back.disabled = step === 0;
    next.hidden = step === STEPS.length - 1;
    save.className = step === STEPS.length - 1 ? "button-primary" : "button";
  }

  // Each value that may be changed at launch has an "Add to survey" tick: ticked, the launch
  // form asks for it, with this default filled in (listed at the top of the Survey step).
  function askButton(name, after = () => {}) {
    const toggle = element("button", "ask-toggle");
    toggle.type  = "button";
    const draw = () => {
      const on = draft.ask.includes(name);
      toggle.setAttribute("aria-pressed", String(on));
      toggle.textContent = on ? "✓ In survey" : "+ Add to survey";
      toggle.title = on ? "Asked at launch with this default filled in; click to stop asking"
                        : "Ask for this at launch, with this default filled in";
    };
    toggle.addEventListener("click", (event) => {
      event.preventDefault();
      draft.ask = draft.ask.includes(name) ? draft.ask.filter((item) => item !== name) : [...draft.ask, name];
      after();
      draw();
    });
    draw();
    return toggle;
  }

  // Whether the name and file name were typed by the person (kept) or filled in (may follow the
  // playbook chosen), and what fills them from a playbook (set while the boxes are drawn).
  let typedName = Boolean(template || draft.name);
  let typedSlug = Boolean(template || draft.slug);
  let nameFromPlaybook = () => {};

  function drawRuns() {
    const name = input(draft.name, "Deploy web");
    name.addEventListener("input", () => { draft.name = name.value; typedName = true; });
    const about = input(draft.description, "What it does, in a sentence");
    about.addEventListener("input", () => { draft.description = about.value; });
    const head = element("div", "builder-head");
    head.append(labelled("Name", name, "", { required: true }), labelled("Description", about));
    if (!template) {
      const where = choice(projects.map((item) => [item.slug, item.name]), draft.project);
      where.addEventListener("change", async () => {
        draft.project = where.value;
        draft.group = [];
        draft.playbook = "";
        draft.repository = "";
        await readProject();
        draw();
      });
      const file = folderName(input(draft.slug, "deploy_web"));
      file.addEventListener("input", (event) => { draft.slug = file.value.trim(); if (event.isTrusted) typedSlug = true; });
      folderFollows(name, file);
      // A playbook chosen names the template, its first play's name or else its file's, in
      // whichever of the two boxes nobody has typed in.
      nameFromPlaybook = (path) => {
        const book  = (project?.playbooks ?? []).find((item) => item.path === path);
        const found = namesFromPlaybook(path, book?.plays?.find(Boolean) ?? "");
        if (!typedName && found.name) {
          draft.name = name.value = found.name;
          name.dispatchEvent(new Event("input"));
          typedName = false;
        }
        if (!typedSlug && found.slug) {
          draft.slug = file.value = found.slug;
          typedSlug = false;
        }
      };
      const known = groups.get(draft.project) ?? [];
      const group = choice([["", "No group"], ...known.map((path) => [path.join("/"), path.join(" / ")])], draft.group.join("/"));
      group.addEventListener("change", () => { draft.group = group.value ? group.value.split("/") : []; });
      head.append(labelled("Project", where, "", { required: true }), labelled("File name", file, "Lowercase letters, digits, dashes and underscores", { required: true }),
                  labelled("Group", group, "Groups are folders; make one with New group"));
    }
    const runs = element("div", "builder-head");
    const repositories = project?.repositories ?? [];
    if (repositories.length > 1) {
      if (!draft.repository) draft.repository = repositories[0].name;
      const repository = choice(repositories.map((item) => [item.name, item.name]), draft.repository);
      repository.addEventListener("change", () => { draft.repository = repository.value; draft.playbook = ""; draw(); });
      runs.append(labelled("Repository", repository));
    }
    const books = (project?.playbooks ?? []).filter((book) => repositories.length < 2 || book.repository === draft.repository);
    let playbook;
    if (books.length) {
      if (!draft.playbook) {
        draft.playbook = books[0].path;
        nameFromPlaybook(draft.playbook);
      }
      const listed = books.some((book) => book.path === draft.playbook) ? [] : [draft.playbook];
      // Searched by path or by the names of its plays.
      playbook = pickOne({
        options: [...listed, ...books.map((book) => book.path)], value: draft.playbook,
        change: (path) => { draft.playbook = path; nameFromPlaybook(path); },
        // A playbook's named plays beside its path; a play with no name adds nothing to say.
        labels: Object.fromEntries(books.filter((book) => book.plays?.some(Boolean))
          .map((book) => [book.path, `${book.path} (${book.plays.filter(Boolean).join(", ")})`])),
        placeholder: "Search the playbooks", label: "Playbook",
      });
    } else {
      playbook = input(draft.playbook, "site.yml");
      playbook.addEventListener("input", () => { draft.playbook = playbook.value.trim(); });
      playbook.addEventListener("change", () => nameFromPlaybook(draft.playbook));
    }
    // A playbook that does not read, or is not in the project's files, is said here, before it fails a run.
    const broken = (project?.unreadable ?? []).find((book) => book.path === draft.playbook
                                                     && (repositories.length < 2 || book.repository === draft.repository));
    const gone   = !broken && draft.playbook && books.length && !books.some((book) => book.path === draft.playbook)
                   ? `${draft.playbook} is not among the playbooks found in the project; check that it is in its files.` : "";
    const warning = broken ? `Could not be read (line ${broken.line}): ${broken.message} A launch will not start until it is fixed; Edit playbook on the Launch page opens it.` : gone;
    const field = labelled("Playbook", playbook, warning || (books.length ? "Playbooks found in the project" : "Its path in the repository; sync the project to choose from a list"), { required: true });
    if (warning) field.querySelector(".help").style.color = "var(--failed)";
    runs.append(field);
    const usesNamed = draft.inventories.length > 0 || (!draft.inventory && named.length > 0);
    let mode = usesNamed ? "named" : "path";
    const from = radios([["named", "Inventories from the Inventory page"], ["path", "A file in the repository or on the server"]], mode, (value) => {
      mode = value;
      if (value === "path") {
        draft.inventories = [];
        draft.ask = draft.ask.filter((item) => item !== "inventories");
      }
      else draft.inventory = "";
      drawWhere(value);
    }, "Hosts from");
    runs.append(labelled("Hosts from", from, "", { required: true }));
    const where = element("div", "template-hosts");
    function drawWhere(mode) {
      if (mode === "path") {
        const inventory = input(draft.inventory, "inventory/production.ini");
        inventory.addEventListener("input", () => { draft.inventory = inventory.value.trim(); });
        // The project's files that look like inventories, as Playbook lists its playbooks.
        const offered = (project?.inventory_files ?? []).filter((item) => repositories.length < 2 || item.repository === draft.repository)
          .map((item) => item.path);
        where.replaceChildren(labelled("Inventory file", inventory, `A path in the repository, or on the server; YAML or INI${offered.length ? ". Choose one found in the project, or type it" : ""}`,
                                       { required: true }), suggest(inventory, offered, "template-inventory-files"));
        return;
      }
      const picker = pickMany({
        options: named.map((item) => item.slug), chosen: draft.inventories, change: (list) => { draft.inventories = list; },
        labels: Object.fromEntries(named.map((item) => [item.slug, item.kind === "filtered" ? `${item.name} (${item.limit} of ${item.from})` : item.name])),
        placeholder: "Search the inventories", label: "Add an inventory", unknown: "Not an inventory here",
        none: "No inventories yet; make one on the Inventory page.",
      });
      // Asked at launch, the person launching picks the inventories, these filled in.
      const asking = element("p", "small muted ask-line", "Several are combined, as Ansible does. With none chosen, it asks for one each time it is launched. ");
      asking.append(askButton("inventories"));
      where.replaceChildren(asking, picker);
    }
    drawWhere(mode);
    body.replaceChildren(head, element("h3", "section-title", "Playbook and hosts"), runs, where);
  }

  function drawDefaults() {
    const values = draft.defaults;
    const grid = element("div", "builder-head");
    const limit = input(values.limit, "Every host");
    limit.addEventListener("input", () => { values.limit = limit.value.trim(); });
    // Tags as chips: the playbook's own tags are not known to this page, so none are offered.
    const tags = pickMany({
      options: [], chosen: values.tags, change: (list) => { values.tags = list; },
      placeholder: "All tasks", label: "Add a tag", free: tagFits,
    });
    const skip = pickMany({
      options: [], chosen: values.skip_tags, change: (list) => { values.skip_tags = list; },
      placeholder: "None", label: "Add a skipped tag", free: tagFits,
    });
    // How plays go through their hosts; a play that names its own strategy keeps it. The first
    // choice leaves it out of the file, to follow the server's default.
    const strategy = choice([["", defaultWords("strategy", fallbacks)],
                             ["linear", "Linear: each task on every host, then the next"],
                             ["free", "Free: each host at its own pace"],
                             ["host_pinned", "Host pinned: free, on at most Forks hosts at once"]], draft.strategy ?? "", "Strategy");
    strategy.addEventListener("change", () => { draft.strategy = strategy.value || null; });
    // A number box: empty means the placeholder's value; a wrong number is said at the box, left
    // unset in the draft, remembered in ``typed`` and refused when the form is saved.
    const numberBox = (key, label, unit, placeholder, current, empty, set) => {
      const field = numberField(key in typed ? typed[key] : current ?? "", { ...LIMITS[key], unit, placeholder, empty, label, change: set });
      field.input.addEventListener("input", () => { typed[key] = field.input.validity.badInput ? "e" : field.input.value; });
      if (key in typed) field.input.dispatchEvent(new Event("input"));
      return field;
    };
    // Empty follows the server's default, said in the placeholder; it is never written.
    // The box is narrow, so the placeholder is the value alone and the line under it says whose.
    const placeholder = (name) => defaultWords(name, fallbacks).replace(/^[^:]*: /, "");
    const forks = numberBox("forks", "Forks", "hosts at once", placeholder("forks"), draft.forks, null, (value) => { draft.forks = value; });
    const timeLimit = numberBox("time_limit", "Time limit", "minutes", placeholder("time_limit"),
                                draft.time_limit === "none" ? null : draft.time_limit, null, (value) => { draft.time_limit = value; });
    // No limit, even when the server sets a default one: written as time_limit: none.
    const noLimit = element("label", "small no-limit");
    const noLimitBox = element("input");
    noLimitBox.type = "checkbox";
    noLimitBox.checked = draft.time_limit === "none";
    noLimit.append(noLimitBox, " No limit");
    noLimit.title = "Runs of this template are never stopped for taking too long, whatever the server's default";
    const limitInput = timeLimit.querySelector?.("input") ?? timeLimit.input;
    const showNoLimit = () => { if (limitInput) limitInput.disabled = noLimitBox.checked; };
    noLimitBox.addEventListener("change", () => {
      draft.time_limit = noLimitBox.checked ? "none" : null;
      if (noLimitBox.checked && limitInput) limitInput.value = "";
      showNoLimit();
    });
    showNoLimit();
    const timeLimitHolder = element("div", "time-limit-field");
    timeLimitHolder.append(timeLimit, noLimit);
    const verbosity = choice([["", defaultWords("verbosity", fallbacks)], ...[0, 1, 2, 3, 4].map((level) => [String(level), level ? "-" + "v".repeat(level) : "Normal"])],
                             isSet(values.verbosity) ? String(values.verbosity) : "", "Verbosity");
    verbosity.addEventListener("change", () => { values.verbosity = verbosity.value === "" ? null : Number(verbosity.value); });
    // On, off, or left out to follow the server's default.
    const flag = (name, holder, label) => radios([["", defaultWords(name, fallbacks)], ["true", "On"], ["false", "Off"]],
                                                 isSet(holder[name]) ? String(holder[name]) : "",
                                                 (value) => { holder[name] = value === "" ? null : value === "true"; }, label);
    const askTick = (name) => askButton(name, () => {
      if (name === "vars") allowedHolder.hidden = !draft.ask.includes("vars");
    });
    // On the field's name line, so every toggle sits at the same height.
    const withAsk = (field, name) => {
      field.querySelector(".name").append(askTick(name));
      return field;
    };
    // Next to the limit: a launch with none is refused, so nothing runs on every host by slip.
    const limitField = withAsk(labelled("Limit", limit, "May hold {{ survey.name }}, {{ now.date }}…; filled in at launch"), "limit");
    const need = element("label", "small require-limit");
    const needBox = element("input");
    needBox.type = "checkbox";
    needBox.checked = Boolean(draft.require_limit);
    needBox.addEventListener("change", () => { draft.require_limit = needBox.checked; });
    need.title = "Refuse a launch with an empty limit, so nothing runs on every host by slip";
    need.append(needBox, " Require");
    limitField.querySelector(".name").append(need);
    grid.append(limitField,
                withAsk(labelled("Tags", tags, "Type a tag and press Enter"), "tags"),
                withAsk(labelled("Skipped tags", skip, "Type a tag and press Enter"), "skip_tags"),
                labelled("Forks", forks, `Hosts worked on at once. Empty: ${defaultWords("forks", fallbacks)}`),
                labelled("Strategy", strategy, "For plays that name none of their own"),
                labelled("Time limit", timeLimitHolder, `A run is stopped after this; its credentials go with it. Empty: ${defaultWords("time_limit", fallbacks)}`),
                withAsk(labelled("Verbosity", verbosity), "verbosity"));
    if (template?.slug) attachFill(limit, () => ({ org: organization, project: template.project, template: template.slug }));
    const flags = element("div", "builder-head");
    flags.append(withAsk(labelled("Check mode", flag("check", values, "Check mode"), "Says what would change"), "check"),
                 withAsk(labelled("Diff", flag("diff", values, "Diff"), "Shows changes to files"), "diff"),
                 labelled("Become", flag("become", draft, "Become"), "Runs tasks with sudo or similar"));
    const vars = element("div", "repo-rows");
    const add = element("button", "button", "Add a variable");
    add.type = "button";
    const rows = Object.entries(values.vars).map(([name, value]) => ({ name, value: showValue(value) }));
    // The variable names this page knows, for "may be set at launch": the rows above and the
    // survey's questions (the list is changed in place, as the picker reads it when it opens).
    const known = [];
    const learn = () => known.splice(0, known.length, ...new Set([...rows.map((row) => row.name), ...draft.survey.map((question) => question.name)].filter((item) => VARIABLE.test(item))));
    learn();
    const sync = () => { values.vars = Object.fromEntries(rows.filter((row) => row.name).map((row) => [row.name, readValue(row.value)])); learn(); };
    function drawVars() {
      vars.replaceChildren(...rows.map((row, index) => {
        const line = element("div", "repo-row var-row");
        const name = input(row.name, "http_port");
        name.addEventListener("input", () => { row.name = name.value.trim(); sync(); });
        const value = input(row.value, "8080");
        value.addEventListener("input", () => { row.value = value.value; sync(); });
        const remove = element("button", "button", "Remove");
        remove.type = "button";
        remove.addEventListener("click", () => { rows.splice(index, 1); sync(); drawVars(); });
        line.append(labelled("Variable", name), labelled("Value", value, "true, false, numbers and JSON are read as such"), remove);
        return line;
      }));
    }
    add.addEventListener("click", () => { rows.push({ name: "", value: "" }); drawVars(); });
    drawVars();
    // Who hears how its runs went.
    draft.notify ??= {};
    const tell = element("div", "builder-head");
    const tellTo = pickPeople(organization, { chosen: draft.notify.to ?? [], change: (list) => { draft.notify.to = list; }, label: "Add a recipient" });
    const tellWhen = radios([["failure", "When a run fails"], ["fixed", "When it works again"], ["always", "After every run"]],
                            draft.notify.when ?? "failure", (value) => { draft.notify.when = value; }, "When");
    tell.append(labelled("Email", tellTo, "People, groups or teams (their accounts' addresses), or addresses the organization allows"),
                labelled("When", tellWhen));
    const allowed = pickMany({
      options: known, chosen: draft.allow_vars, change: (list) => { draft.allow_vars = list; },
      placeholder: "Any variable", label: "Add a variable that may be set",
      free: (text) => VARIABLE.test(text) || "Letters, digits and _, not starting with a digit",
    });
    const allowedHolder = labelled("Variables that may be set at launch", allowed, "Type a name or choose one above; empty allows any");
    allowedHolder.hidden = !draft.ask.includes("vars");
    const varsHead = element("div", "section-head");
    varsHead.append(element("h3", "section-title", "Variables"), askTick("vars"));
    body.replaceChildren(grid, flags, varsHead, vars, add, allowedHolder,
                         element("h3", "section-title", "Tell people"), tell,
                         element("h3", "section-title", "Launch by webhook"), webhookFields(draft));
  }

  function drawAccess() {
    const picker = pickMany({
      options: [...credentials].sort(), chosen: draft.credentials, change: (list) => { draft.credentials = list; },
      placeholder: "Search the organization's credentials", label: "Add a credential",
      unknown: "Not a credential in this organization", none: "This organization has no credentials yet.",
    });
    const heading = element("h3", "section-title", "Credentials it uses ");
    heading.append(askButton("credentials"));
    body.replaceChildren(heading,
                         element("p", "small muted", "Their secrets are handed to its runs: SSH keys through an agent, passwords as Ansible's own variables."),
                         picker);
  }

  // The launch values ticked "Add to survey" on the Defaults step come first, each with its
  // default; then the template's own questions.
  function drawSurvey() {
    const asked = element("div", "launch-asks");
    const label = Object.fromEntries(ASK);
    asked.append(...(draft.ask.length ? ASK.filter(([name]) => draft.ask.includes(name)).map(([name]) => {
      const row = element("div", "launch-ask");
      const remove = element("button", "button", "Remove");
      remove.type  = "button";
      remove.title = `Stop asking for ${label[name]} at launch`;
      remove.addEventListener("click", () => {
        draft.ask = draft.ask.filter((item) => item !== name);
        drawSurvey();
      });
      row.append(element("span", "name", label[name]), element("span", "small muted grow", defaultText(name)), remove);
      return row;
    }) : [element("p", "small muted", "None. Tick “Add to survey” beside a value on the Defaults step to ask for it here.")]));
    const holder = element("div");
    drawSurveyEditor(holder, draft.survey);
    body.replaceChildren(element("h3", "section-title", "Launch values"),
                         element("p", "small muted", "Asked at launch, filled in with the template's defaults."), asked,
                         element("h3", "section-title", "Questions"),
                         element("p", "small muted", "Each answer becomes a variable."), holder);
  }

  function defaultText(name) {
    const value = draft.defaults[name];
    if (name === "vars") return draft.allow_vars.length ? `Only ${draft.allow_vars.join(", ")}` : "Any variable";
    if (typeof value === "boolean") return value ? "Default: on" : "Default: off";
    if (Array.isArray(value)) return value.length ? `Default: ${value.join(", ")}` : "Default: none";
    if (name === "verbosity") return value ? `Default: -${"v".repeat(value)}` : "Default: normal";
    return value ? `Default: ${value}` : name === "limit" ? "Default: every host" : "Default: none";
  }

  function drawPresets() {
    const holder = element("div");
    drawPresetEditor(holder, draft.presets, draft.survey, draft.ask);
    body.replaceChildren(element("p", "small muted", "Named sets of answers and launch values that fill the launch form in one click. "
                                 + "Launch values appear here once the template lets them be changed."), holder);
  }

  function draw() {
    note.hidden = true;
    drawSteps();
    [drawRuns, drawDefaults, drawAccess, drawSurvey, drawPresets][step]();
  }

  function problem() {
    if (!draft.name.trim()) return [0, "Give the template a name."];
    if (!template && !SLUG.test(draft.slug)) return [0, "Give the template a file name of lowercase letters, digits, dashes and underscores."];
    if (!draft.playbook) return [0, "Choose the playbook it runs."];
    const badNumber = numberProblem(typed);
    if (badNumber) return [1, badNumber];
    const wrong = surveyProblem(draft.survey);
    if (wrong) return [3, wrong];
    const badPreset = presetsProblem(draft.presets);
    return badPreset ? [4, badPreset] : null;
  }

  const finished = () => ({ ...draft, survey: draft.survey.map((question) => ({ ...question, label: question.label || question.name })) });
  const path = () => (draft.file ? draft.file
    : ["orgs", organization, "projects", draft.project, "templates", ...draft.group, `${draft.slug}.yml`].join("/"));
  const reopen = () => openTemplateForm(container, organization, draft, projects, groups, done, { start: step });
  const closed = (saved) => done(saved, template ? null : `${draft.project}/${draft.slug}`);

  // A new template from the example: the editor, with whatever the form has so far put in.
  function fromExample() {
    if (!draft.project) {
      note.hidden = false;
      setText(note, "Make a project first: a template belongs to one.");
      return;
    }
    const place = (name) => ["orgs", organization, "projects", draft.project, "templates", ...draft.group, `${name}.yml`].join("/");
    openExample(container, organization, {
      kind: "template", place, name: SLUG.test(draft.slug) ? draft.slug : "",
      top: { name: draft.name, playbook: draft.playbook, inventory: draft.inventory },
      done: (saved, name) => done(saved, saved && name ? `${draft.project}/${name}` : null),
    });
  }

  // `direct` saves at once when nothing stands in the way (Save); without it the change is shown first.
  async function review(fromForm, direct = false) {
    if (!fromForm && !template) {
      fromExample();
      return;
    }
    const found = fromForm ? problem() : null;
    if (found) {
      step = found[0];
      draw();
      note.hidden = false;
      setText(note, found[1]);
      pointAtMissing(container);
      return;
    }
    if (split) {
      if (!fromForm) {
        location.href = `config.html${inOrganization("", organization)}#${encodeURIComponent(draft.file)}`;
        return;
      }
      await reviewSplit(direct);
      return;
    }
    const place = path();
    const response = await fetch(inOrganization(`api/config/file?path=${encodeURIComponent(place)}`, organization));
    const file = response.ok ? await response.json() : { text: "", base: "" };
    openEditor(container, organization, { ...file, path: place }, closed,
               fromForm ? templateYaml(finished()) : null, null, { review: fromForm, direct });
  }

  // A template split into a .d folder: its own file, and one file per survey question kept in
  // survey.d and each preset in presets.d. New ones go in its own file; removed ones' files go.
  async function reviewSplit(direct = false) {
    const folder  = draft.file.replace(/template\.ya?ml$/, "");
    const asked   = new Map((await piecesIn(organization, folder, "survey.d")).map((item) => [pieceName(item), item]));
    const kept    = new Map((await piecesIn(organization, folder, "presets.d")).map((item) => [pieceName(item), item]));
    const whole   = finished();
    const wanted  = new Map([[draft.file, templateYaml(whole, { survey: new Set(asked.keys()), presets: new Set(kept.keys()) })]]);
    for (const question of whole.survey) {
      if (asked.has(question.name)) wanted.set(asked.get(question.name), `${toYaml(questionYaml(question))}\n`);
    }
    for (const preset of whole.presets) {
      if (kept.has(preset.slug)) wanted.set(kept.get(preset.slug), `${toYaml(presetYaml(preset))}\n`);
    }
    const removed = [
      ...[...asked].filter(([name]) => !whole.survey.some((question) => question.name === name)).map(([, item]) => item),
      ...[...kept].filter(([name]) => !whole.presets.some((preset) => preset.slug === name)).map(([, item]) => item)];
    await reviewFiles(container, organization, {
      wanted, removed, focus: draft.file, done: closed, back: reopen, direct,
      textAddress: `config.html${inOrganization("", organization)}#${encodeURIComponent(draft.file)}`,
    });
  }

  back.addEventListener("click", () => { step -= 1; draw(); });
  next.addEventListener("click", () => { step += 1; draw(); });
  save.addEventListener("click", () => review(true, true));
  look.addEventListener("click", () => review(true));
  text.addEventListener("click", () => review(false));
  quit.addEventListener("click", () => done(false));

  readProject().then(draw, draw);
}


// A new template's name and file name, from the playbook it runs: its first play's name when it
// has one ("Check the homelab" and check_the_homelab), or else the file's (patch-servers.yml
// gives "Patch servers" and patch-servers).
export function namesFromPlaybook(path, play = "") {
  if (play.trim()) return { name: play.trim(), slug: folderNameFrom(play) };
  const base  = String(path ?? "").split("/").pop().replace(/\.ya?ml$/, "");
  const words = base.replace(/[-_.]+/g, " ").trim();
  const name  = words ? words[0].toUpperCase() + words.slice(1) : "";
  const slug  = base.toLowerCase().replace(/[^a-z0-9_-]+/g, "-").replace(/^[-_]+|[-_]+$/g, "").slice(0, 63);
  return { name, slug };
}
