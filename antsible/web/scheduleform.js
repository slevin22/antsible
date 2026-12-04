// Making or changing a schedule in the GUI. The rule is previewed as it is typed: in plain words,
// with its next five times. The form only writes the schedule's file, through the code editor,
// which checks it against the whole config, shows the change and saves it.

// =============================================================================
// Imports
// =============================================================================

import { element, setText, fillOptions, linkTo }        from "./dom.js";
import { backBar, choice, folderFollows, folderName, input, labelled, pointAt } from "./forms.js";
import { openEditor }                                   from "./editor.js";
import { openExample }                                  from "./examples.js";
import { attachFill, NOW_NAMES }                        from "./fillpreview.js";
import { inOrganization }                               from "./orgs.js";
import { send }                                         from "./session.js";
import { toYaml }                                       from "./yamlout.js";


// =============================================================================
// Constants
// =============================================================================

const SLUG          = /^[a-z0-9][a-z0-9_-]{0,62}$/;
const PREVIEW_MS    = 400;
// A new schedule's rule: every day, so one kept by mistake still runs on the days expected.
const DEFAULT_RULE  = "day at 02:00";
const DEFAULT_CRON  = "0 2 * * *";
const IF_RUNNING    = [["skip", "Skip this time"], ["queue", "Queue another run"], ["run anyway", "Run anyway"]];
const EXAMPLES      = "Such as: day at 02:00 · weekday at 02:00 · monday and thursday at 18:30 · "
                    + "first monday of the month at 09:00 · hour at :15 · 15 minutes";


// =============================================================================
// Helpers
// =============================================================================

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
    [schedule.kind === "workflow" ? "workflow" : schedule.kind === "read" ? "read" : "run"]: schedule.target,
    source: schedule.kind === "read" && schedule.source ? schedule.source : undefined,
    [schedule.cron ? "cron" : "every"]: schedule.rule,
    timezone: schedule.timezone && schedule.timezone !== "UTC" ? schedule.timezone : undefined,
    if_running: schedule.kind !== "read" && schedule.if_running !== "skip" ? schedule.if_running : undefined,
    ...(schedule.kind === "template" ? schedule.values : {}),
    answers: schedule.kind === "read" ? undefined : schedule.answers,
    paused: schedule.paused || undefined,
  })}\n`;
}


// =============================================================================
// Core logic
// =============================================================================

// Open the form in ``container``. ``schedule`` is its view from the server, or null for a new
// one; ``targets`` are the templates, workflows and inventories (kind "read") it may run,
// ``projects`` the projects; ``start`` fills a new one (an inventory read, say).
export function openScheduleForm(container, organization, schedule, targets, projects, done, start = {}) {
  const draft = structuredClone(schedule ?? { ...{
    project: projects[0]?.slug ?? "", slug: "", name: "", description: "", kind: "template",
    target: "", rule: DEFAULT_RULE, cron: false,
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC", if_running: "skip",
    values: {}, answers: {}, paused: false, file: "",
  }, ...start });
  const head    = element("div", "builder-head");
  const runs    = element("div", "builder-head");
  const when    = element("div", "builder-head");
  const preview = element("div", "rule-preview");
  const extra   = element("div", "builder-head");
  const note    = element("p", "small failed");
  note.hidden   = true;
  const save    = element("button", "button-primary", "Save");
  const look    = element("button", "button", "Review the change");
  const text    = element("button", "button", "Edit as text");
  if (!schedule) text.textContent = "Start from an example";
  const quit    = element("button", "button", "Cancel");
  const actions = element("div", "form-actions");
  actions.append(save, look, text, quit);
  container.replaceChildren(backBar(() => done(false), "Leave without saving", schedule ? `‹ ${schedule.name}` : "‹ Schedules"), head, element("h3", "section-title", "What it runs"), runs,
                            element("h3", "section-title", "When"), when, preview,
                            element("h3", "section-title", "With"), extra, note, actions);

  // An inventory read is the organization's, so its targets are every inventory.
  const owned = () => targets.filter((item) => item.kind === draft.kind && (draft.kind === "read" || item.project === draft.project));
  const chosenTarget = () => owned().find((item) => item.slug === draft.target || item.name === draft.target);

  function drawHead() {
    const name = input(draft.name, "Nightly patch");
    name.addEventListener("input", () => { draft.name = name.value; });
    const about = input(draft.description, "What it does, in a sentence");
    about.addEventListener("input", () => { draft.description = about.value; });
    head.replaceChildren(labelled("Name", name, "", { required: true }), labelled("Description", about));
    if (!schedule && draft.kind !== "read") {
      const project = choice(projects.map((item) => [item.slug, item.name]), draft.project);
      project.addEventListener("change", () => { draft.project = project.value; draft.target = ""; drawRuns(); drawExtra(); });
      const file = folderName(input(draft.slug, "nightly_patch"));
      file.addEventListener("input", () => { draft.slug = file.value.trim(); });
      folderFollows(name, file);
      head.append(labelled("Project", project, "", { required: true }), labelled("File name", file, "Lowercase letters, digits, dashes and underscores", { required: true }));
    } else if (!schedule) {
      const file = folderName(input(draft.slug, "read_datacenter"));
      file.addEventListener("input", () => { draft.slug = file.value.trim(); });
      folderFollows(name, file);
      head.append(labelled("File name", file, "schedules/<this>.yml in the organization's folder", { required: true }));
    }
  }

  function drawRuns() {
    const kinds = [["template", "A template"], ["workflow", "A workflow"],
                   ...(targets.some((item) => item.kind === "read") ? [["read", "An inventory read"]] : [])];
    // A saved schedule keeps its kind: moving between a project and the organization is a new file.
    const kind = choice(schedule ? kinds.filter(([value]) => (value === "read") === (draft.kind === "read")) : kinds, draft.kind);
    kind.addEventListener("change", () => { draft.kind = kind.value; draft.target = ""; drawHead(); drawRuns(); drawExtra(); });
    const options = owned().map((item) => [item.slug, item.name]);
    const match   = chosenTarget();
    if (match) draft.target = match.slug;
    if (!draft.target && options.length) draft.target = options[0][0];
    const target = choice(options.length ? options : [["", draft.kind === "read" ? "No inventories" : "None in this project"]], draft.target);
    target.addEventListener("change", () => { draft.target = target.value; draft.source = ""; drawRuns(); drawExtra(); });
    // An inventory of several sources may be read whole or one source at a time.
    const sources = draft.kind === "read" ? [...(chosenTarget()?.sources ?? [])] : [];
    if (draft.source && !sources.includes(draft.source)) sources.push(draft.source);
    const source = choice([["", "All of them"], ...sources.map((name) => [name, name])], draft.source ?? "");
    source.addEventListener("change", () => { draft.source = source.value; });
    const running = choice(IF_RUNNING, draft.if_running);
    running.addEventListener("change", () => { draft.if_running = running.value; });
    // No template in the project yet: say where one is made, rather than leave a dead end.
    const none = [];
    if (!options.length && draft.kind === "template" && draft.project) {
      const note = element("p", "small", "This project has no templates yet. ");
      note.append(linkTo("Make a template", inOrganization(`launch.html?${new URLSearchParams({ make: "template", project: draft.project })}`, organization),
                         "Open a new template's form for this project on the Launch page"));
      none.push(note);
    }
    runs.replaceChildren(labelled("Runs", kind),
                         labelled({ workflow: "Workflow", read: "Inventory" }[draft.kind] ?? "Template", target,
                                  draft.kind === "read" ? "Read again, as Read again on the Inventory page does" : "", { required: true }),
                         ...(sources.length > 1 || draft.source ? [labelled("Sources", source, "Read them all, or just one")] : []),
                         ...none,
                         ...(draft.kind === "read" ? [] : [labelled("If the last run is still going", running)]));
  }

  let timer = null;
  // Only the answer to the latest rule is drawn: an earlier, slower answer never replaces it.
  let previewAsked = 0;
  async function showPreview() {
    const mine  = ++previewAsked;
    const reply = await send("api/schedules/preview", { rule: draft.rule, cron: draft.cron, timezone: draft.timezone });
    if (!reply.ok || mine !== previewAsked) return;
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
      draft.rule = draft.cron ? DEFAULT_CRON : DEFAULT_RULE;
      drawWhen();
    });
    const rule = input(draft.rule, draft.cron ? DEFAULT_CRON : DEFAULT_RULE);
    rule.addEventListener("input", () => { draft.rule = rule.value.trim(); previewSoon(); });
    const timezone = input(draft.timezone, "UTC");
    const list = element("datalist");
    list.id = "schedule-zones";
    fillOptions(list, zones());
    timezone.setAttribute("list", list.id);
    timezone.addEventListener("input", () => { draft.timezone = timezone.value.trim(); previewSoon(); });
    const paused = element("input");
    paused.type = "checkbox";
    paused.checked = draft.paused;
    paused.addEventListener("change", () => { draft.paused = paused.checked; });
    const pausedLabel = element("label", "form-field bool");
    pausedLabel.append(paused, element("span", "name", "Paused"), element("span", "help", "Kept, but does not run"));
    when.replaceChildren(labelled("Written", mode), labelled("Rule", rule, draft.cron ? "Minute hour day month weekday" : EXAMPLES, { required: true }),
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
      attachFill(limit, null, [...(found.survey ?? []).filter((question) => question.type !== "password")
        .map((question) => `survey.${question.name}`), ...NOW_NAMES, "template.name", "project.name", "who"]);
    }
    const answerNames = [...NOW_NAMES, "schedule.name", "project.name"];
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
      if (answer.tagName !== "SELECT") attachFill(answer, null, answerNames);
    }
    extra.replaceChildren(...(parts.length ? parts : [element("p", "small muted", "Nothing to set: it runs with its own defaults.")]));
  }

  // `direct` saves at once when nothing stands in the way (Save); without it the change is shown first.
  async function openText(fromForm, direct = false) {
    note.hidden = true;
    if (!schedule && !fromForm) {
      const read = draft.kind === "read";
      if (!read && !draft.project) {
        note.hidden = false;
        setText(note, "Make a project first: a schedule that runs a template or workflow belongs to one.");
        return;
      }
      // An inventory read is the organization's; any other schedule its project's.
      openExample(container, organization, {
        kind: read ? "inventory-read" : "schedule", name: SLUG.test(draft.slug) ? draft.slug : "",
        top: { name: draft.name, ...(read ? { read: draft.target } : draft.kind === "template" ? { run: draft.target } : {}) },
        place: (name) => (read ? `orgs/${organization}/schedules/${name}.yml` : `orgs/${organization}/projects/${draft.project}/schedules/${name}.yml`),
        done: (saved, name) => done(saved, { ...draft, slug: name ?? draft.slug }),
      });
      return;
    }
    if (!schedule && !SLUG.test(draft.slug)) {
      note.hidden = false;
      setText(note, "Give the schedule a file name of lowercase letters, digits, dashes and underscores.");
      pointAt(container.querySelector(".folder-name-box:not(:disabled)"));
      return;
    }
    const path = schedule ? draft.file : draft.kind === "read" ? `orgs/${organization}/schedules/${draft.slug}.yml`
      : `orgs/${organization}/projects/${draft.project}/schedules/${draft.slug}.yml`;
    const response = await fetch(inOrganization(`api/config/file?path=${encodeURIComponent(path)}`, organization));
    const file = response.ok ? await response.json() : { text: "", base: "" };
    openEditor(container, organization, { ...file, path }, (saved) => done(saved, draft),
               fromForm ? scheduleYaml(draft) : null, null, { review: fromForm, direct });
  }
  save.addEventListener("click", () => openText(true, true));
  look.addEventListener("click", () => openText(true));
  text.addEventListener("click", () => openText(false));
  quit.addEventListener("click", () => done(false));

  drawHead();
  drawRuns();
  drawWhen();
  drawExtra();
}
