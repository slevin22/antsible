// Making or changing a schedule in the GUI. The rule is previewed as it is typed: in plain words,
// with its next five times. The form only writes the schedule's file, through the code editor,
// which checks it against the whole config, shows the change and saves it.

// =============================================================================
// Imports
// =============================================================================

import { element, setText } from "./dom.js";
import { openEditor }       from "./editor.js";
import { EXAMPLES }         from "./examples.js";
import { inOrganization }   from "./orgs.js";
import { send }             from "./session.js";
import { toYaml }           from "./yamlout.js";


// =============================================================================
// Constants
// =============================================================================

const SLUG          = /^[a-z0-9][a-z0-9-]{0,62}$/;
const PREVIEW_MS    = 400;
const IF_RUNNING    = [["skip", "Skip this time"], ["queue", "Queue another run"], ["run anyway", "Run anyway"]];
const EXAMPLES      = "Such as: day at 02:00 · weekday at 02:00 · monday and thursday at 18:30 · "
                    + "first monday of the month at 09:00 · hour at :15 · 15 minutes";


// =============================================================================
// Helpers
// =============================================================================

function labelled(text, control, help = "") {
  const label = element("label", "form-field");
  label.append(element("span", "name", text), control, element("span", "help", help));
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

function zones() {
  try {
    return Intl.supportedValuesOf("timeZone");
  } catch {
    return ["UTC"];
  }
}

// The schedule as the text of its file.
export function scheduleYaml(schedule) {
  return `${toYaml({
    name: schedule.name, description: schedule.description,
    [schedule.kind === "workflow" ? "workflow" : "run"]: schedule.target,
    [schedule.cron ? "cron" : "every"]: schedule.rule,
    timezone: schedule.timezone && schedule.timezone !== "UTC" ? schedule.timezone : undefined,
    if_running: schedule.if_running !== "skip" ? schedule.if_running : undefined,
    ...(schedule.kind === "template" ? schedule.values : {}),
    answers: schedule.answers,
    paused: schedule.paused || undefined,
  })}\n`;
}


// =============================================================================
// Core logic
// =============================================================================

// Open the form in ``container``. ``schedule`` is its view from the server, or null for a new
// one; ``targets`` are the templates and workflows it may run, ``projects`` the projects.
export function openScheduleForm(container, organization, schedule, targets, projects, done) {
  const draft = structuredClone(schedule ?? {
    project: projects[0]?.slug ?? "", slug: "", name: "", description: "", kind: "template",
    target: "", rule: "weekday at 02:00", cron: false,
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC", if_running: "skip",
    values: {}, answers: {}, paused: false, file: "",
  });
  const head    = element("div", "builder-head");
  const runs    = element("div", "builder-head");
  const when    = element("div", "builder-head");
  const preview = element("div", "rule-preview");
  const extra   = element("div", "builder-head");
  const note    = element("p", "small failed");
  note.hidden   = true;
  const save    = element("button", "button-primary", "Review and save");
  const text    = element("button", "button", "Edit the file as text");
  if (!schedule) text.textContent = "Start from an example";
  const quit    = element("button", "button", "Cancel");
  const actions = element("div", "form-actions");
  actions.append(save, text, quit);
  container.replaceChildren(head, element("h3", "section-title", "What it runs"), runs,
                            element("h3", "section-title", "When"), when, preview,
                            element("h3", "section-title", "With"), extra, note, actions);

  const owned = () => targets.filter((item) => item.kind === draft.kind && item.project === draft.project);
  const chosenTarget = () => owned().find((item) => item.slug === draft.target || item.name === draft.target);

  function drawHead() {
    const name = input(draft.name, "Nightly patch");
    name.addEventListener("input", () => { draft.name = name.value; });
    const about = input(draft.description, "What it does, in a sentence");
    about.addEventListener("input", () => { draft.description = about.value; });
    head.replaceChildren(labelled("Name", name), labelled("Description", about));
    if (!schedule) {
      const project = choice(projects.map((item) => [item.slug, item.name]), draft.project);
      project.addEventListener("change", () => { draft.project = project.value; draft.target = ""; drawRuns(); drawExtra(); });
      const file = input(draft.slug, "nightly-patch");
      file.addEventListener("input", () => { draft.slug = file.value.trim(); });
      head.append(labelled("Project", project), labelled("File name", file, "Lowercase letters, digits and dashes"));
    }
  }

  function drawRuns() {
    const kind = choice([["template", "A template"], ["workflow", "A workflow"]], draft.kind);
    kind.addEventListener("change", () => { draft.kind = kind.value; draft.target = ""; drawRuns(); drawExtra(); });
    const options = owned().map((item) => [item.slug, item.name]);
    const match   = chosenTarget();
    if (match) draft.target = match.slug;
    if (!draft.target && options.length) draft.target = options[0][0];
    const target = choice(options.length ? options : [["", "None in this project"]], draft.target);
    target.addEventListener("change", () => { draft.target = target.value; drawExtra(); });
    const running = choice(IF_RUNNING, draft.if_running);
    running.addEventListener("change", () => { draft.if_running = running.value; });
    runs.replaceChildren(labelled("Runs", kind), labelled(draft.kind === "workflow" ? "Workflow" : "Template", target),
                         labelled("If the last run is still going", running));
  }

  let timer = null;
  async function showPreview() {
    const reply = await send("api/schedules/preview", { rule: draft.rule, cron: draft.cron, timezone: draft.timezone });
    if (!reply.ok) return;
    if (reply.body.error) {
      preview.replaceChildren(element("p", "small failed", reply.body.error));
      return;
    }
    const list = element("ul", "rule-times");
    for (const moment of reply.body.next) {
      const at = new Date(moment);
      list.append(element("li", "chip", at.toLocaleString([], { weekday: "short", day: "numeric", month: "short",
                                                             hour: "2-digit", minute: "2-digit", timeZone: draft.timezone })));
    }
    preview.replaceChildren(element("p", "", reply.body.words), list);
  }
  const previewSoon = () => {
    clearTimeout(timer);
    timer = setTimeout(() => showPreview().catch(() => {}), PREVIEW_MS);
  };

  function drawWhen() {
    const mode = choice([["every", "In words"], ["cron", "Cron"]], draft.cron ? "cron" : "every");
    mode.addEventListener("change", () => {
      draft.cron = mode.value === "cron";
      draft.rule = draft.cron ? "0 2 * * 1-5" : "weekday at 02:00";
      drawWhen();
    });
    const rule = input(draft.rule, draft.cron ? "0 2 * * 1-5" : "weekday at 02:00");
    rule.addEventListener("input", () => { draft.rule = rule.value.trim(); previewSoon(); });
    const timezone = input(draft.timezone, "UTC");
    const list = element("datalist");
    list.id = "schedule-zones";
    list.append(...zones().map((name) => { const option = element("option"); option.value = name; return option; }));
    timezone.setAttribute("list", list.id);
    timezone.addEventListener("input", () => { draft.timezone = timezone.value.trim(); previewSoon(); });
    const paused = element("input");
    paused.type = "checkbox";
    paused.checked = draft.paused;
    paused.addEventListener("change", () => { draft.paused = paused.checked; });
    const pausedLabel = element("label", "form-field bool");
    pausedLabel.append(paused, element("span", "name", "Paused"), element("span", "help", "Kept, but does not run"));
    when.replaceChildren(labelled("Written", mode), labelled("Rule", rule, draft.cron ? "Minute hour day month weekday" : EXAMPLES),
                         labelled("Timezone", timezone), pausedLabel, list);
    previewSoon();
  }

  function drawExtra() {
    const found = chosenTarget();
    const parts = [];
    if (draft.kind === "template" && found?.ask?.includes("limit")) {
      const limit = input(draft.values.limit, "Every host");
      limit.addEventListener("input", () => {
        if (limit.value.trim()) draft.values.limit = limit.value.trim();
        else delete draft.values.limit;
      });
      parts.push(labelled("Limit", limit));
    }
    for (const question of found?.survey ?? []) {
      if (question.type === "password") continue;
      const value = draft.answers[question.name];
      const answer = question.options && question.type === "choice"
        ? choice([["", "Its default"], ...question.options.map((option) => [option, option])], value ?? "")
        : input(Array.isArray(value) ? value.join(", ") : value, question.default ?? "");
      answer.addEventListener(answer.tagName === "SELECT" ? "change" : "input", () => {
        if (answer.value) draft.answers[question.name] = answer.value;
        else delete draft.answers[question.name];
      });
      parts.push(labelled(question.label, answer, question.help));
    }
    extra.replaceChildren(...(parts.length ? parts : [element("p", "small muted", "Nothing to set: it runs with its own defaults.")]));
  }

  async function openText(fromForm) {
    note.hidden = true;
    if (!schedule && !SLUG.test(draft.slug)) {
      note.hidden = false;
      setText(note, "Give the schedule a file name of lowercase letters, digits and dashes.");
      return;
    }
    const path = schedule ? draft.file : `orgs/${organization}/projects/${draft.project}/schedules/${draft.slug}.yml`;
    const response = await fetch(inOrganization(`api/config/file?path=${encodeURIComponent(path)}`, organization));
    const file = response.ok ? await response.json() : { text: "", base: "" };
    openEditor(container, organization, { ...file, path }, (saved) => done(saved, draft),
               fromForm ? scheduleYaml(draft) : schedule ? null : EXAMPLES.schedule({ name: draft.name, target: draft.target }));
  }
  save.addEventListener("click", () => openText(true));
  text.addEventListener("click", () => openText(false));
  quit.addEventListener("click", () => done(false));

  drawHead();
  drawRuns();
  drawWhen();
  drawExtra();
}
