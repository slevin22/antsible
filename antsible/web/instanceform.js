// The instance's own settings, for instance administrators: the name shown in the bar, the
// organization runs belong to when they name none, and how long things are kept. They are
// written to instance.yml through the code editor, which checks the change against the whole
// config and shows it before saving. Organizations have their own page, under Oversight.

// =============================================================================
// Imports
// =============================================================================

import { element, setText } from "./dom.js";
import { input, labelled, numberField, numberIn, pointAt } from "./forms.js";
import { openEditor }       from "./editor.js";
import { reviewFiles }      from "./filereview.js";
import { inOrganization }   from "./orgs.js";
import { toYaml }           from "./yamlout.js";


// =============================================================================
// Helpers
// =============================================================================

// How long things are kept, as the server accepts it (config/kinds.py); the activity log may
// also be 0 (for ever) but never 1 to 29 days.
const RUNS_DAYS     = { min: 0, max: 36500 };
const RUNS_KEEP     = { min: 0, max: 1_000_000 };
const ACTIVITY_DAYS = { min: 0, max: 36500 };
const ACTIVITY_FLOOR = 30;

// instance.yml as the text of its file: every setting the forms know, so a form that changes one
// part (retention, the integrations, the template defaults) keeps the rest.
export function instanceYaml(instance) {
  const defined = (values) => Object.fromEntries(Object.entries(values ?? {}).filter(([, value]) => value !== undefined && value !== null));
  const runs = defined({ days: instance.retention?.runs?.days, keep: instance.retention?.runs?.keep });
  const activity = defined({ days: instance.retention?.activity?.days });
  return `${toYaml({
    name: instance.name || undefined, default_organization: instance.default_organization || undefined,
    environments: defined(instance.environments), galaxy_keyring: instance.galaxy_keyring || undefined,
    // Left out when nothing is kept for a set time, rather than written empty (which the server
    // refuses).
    retention: Object.keys(runs).length || Object.keys(activity).length ? defined({ runs, activity }) : undefined,
    integrations: defined(instance.integrations),
    template_defaults: defined(instance.template_defaults),
  })}\n`;
}

// What instance.yml holds now, from ``orgs`` (the reply of api/orgs, for a server administrator),
// as instanceYaml takes it.
export function instanceDraft(orgs) {
  const rest = structuredClone(orgs.instance_rest ?? {});
  const draft = { name: orgs.instance, default_organization: orgs.default_organization ?? "",
                  retention: structuredClone(orgs.retention ?? {}), ...rest };
  draft.retention.runs ??= {};
  draft.retention.activity ??= {};
  draft.integrations ??= {};
  draft.template_defaults ??= {};
  return draft;
}

// Save a change to instance.yml at once, through the config editor's checks: ``change(draft)``
// makes it. When something stands in the way, ``container`` shows the change and says what;
// ``done(saved)`` follows either way.
export async function saveInstanceChange(container, orgs, change, done) {
  const organization = orgs.organizations[0]?.slug ?? "";
  const draft = instanceDraft(orgs);
  change(draft);
  await reviewFiles(container, organization, {
    wanted: [["instance.yml", instanceYaml(draft)]], focus: "instance.yml", direct: true,
    saveText: "Save", textAddress: "config.html", done,
    back: () => done(false),
  });
}



// =============================================================================
// Core logic
// =============================================================================

// Draw the instance settings into ``node`` for ``orgs`` (the reply of api/orgs).
export async function drawInstance(node, orgs) {
  const anyOrganization = orgs.organizations[0]?.slug ?? "";
  const read = async (path) => {
    const response = await fetch(inOrganization(`api/config/file?path=${encodeURIComponent(path)}`, anyOrganization));
    return response.ok ? response.json() : { text: "", base: "" };
  };
  const current = await read("instance.yml");
  const draft = instanceDraft(orgs);

  const settings = element("div", "builder-head");
  const name = input(draft.name, "Antsible");
  name.addEventListener("input", () => { draft.name = name.value.trim(); });
  const fallback = element("select", "field");
  for (const [slug, text] of [["", "None"], ...orgs.organizations.map((item) => [item.slug, item.name])]) {
    const option = element("option", "", text);
    option.value = slug;
    fallback.append(option);
  }
  fallback.value = draft.default_organization;
  fallback.addEventListener("change", () => { draft.default_organization = fallback.value; });
  settings.append(labelled("Instance name", name, "Shown in the bar and the page titles"),
                  labelled("Default organization", fallback, "Where runs that name no organization belong"));
  const keeping = element("div", "builder-head");
  const number = (value, limits, unit, placeholder, label, change) => numberField(value, { ...limits, unit, placeholder, label, change });
  const runsDays     = number(draft.retention.runs.days, RUNS_DAYS, "days", "Forever", "Keep runs for", (value) => { draft.retention.runs.days = value; });
  const runsKeep     = number(draft.retention.runs.keep, RUNS_KEEP, "runs per project", "No limit", "Keep at most", (value) => { draft.retention.runs.keep = value; });
  const activityDays = number(draft.retention.activity.days, ACTIVITY_DAYS, "days", "Forever", "Keep the activity log for", (value) => { draft.retention.activity.days = value; });
  keeping.append(
    labelled("Keep runs for", runsDays, "Runs older than this are removed, with what they left. 0 or empty: forever"),
    labelled("Keep at most", runsKeep, "A project may set its own in its settings. 0 or empty: no limit"),
    labelled("Keep the activity log for", activityDays, "At least 30, so the audit trail cannot be quietly emptied. 0 or empty: forever"));
  const note = element("p", "small failed");
  note.hidden = true;
  // The first retention box holding something the server would refuse, as a sentence, or "".
  function problem() {
    for (const [name, field, limits] of [["Keep runs for", runsDays, RUNS_DAYS], ["Keep at most", runsKeep, RUNS_KEEP],
                                         ["Keep the activity log for", activityDays, ACTIVITY_DAYS]]) {
      const found = field.input.validity.badInput ? "A whole number" : numberIn(field.input.value, limits).problem;
      if (found) { pointAt(field.input); return `${name}: ${found}`; }
    }
    const logDays = numberIn(activityDays.input.value, ACTIVITY_DAYS).value;
    if (logDays > 0 && logDays < ACTIVITY_FLOOR) { pointAt(activityDays.input); return `Keep the activity log for: At least ${ACTIVITY_FLOOR}, or 0 for ever`; }
    return "";
  }
  const saveInstance = element("button", "button", "Save");
  const lookInstance = element("button", "button", "Review the change");
  for (const button of [saveInstance, lookInstance]) button.type = "button";
  const instanceActions = element("div", "form-actions");
  instanceActions.append(saveInstance, lookInstance);

  const editor = element("div", "builder");
  editor.hidden = true;

  const parts = [element("h3", "section-title", "This instance"), settings,
                 element("h3", "section-title", "How long things are kept"), keeping,
                 element("p", "small muted", "A sweep applies these once a day and notes what it removed in each organization's activity log."),
                 note, instanceActions, editor];
  node.replaceChildren(...parts);

  // `direct` saves at once when nothing stands in the way (Save); without it the change is shown first.
  const openFile = (path, file, text, after, direct = false) => {
    for (const part of parts.slice(0, -1)) part.hidden = true;
    editor.hidden = false;
    openEditor(editor, anyOrganization, { ...file, path }, async (saved) => {
      if (saved) after();
      else drawInstance(node, orgs);
    }, text, null, { review: true, direct, onBack: () => drawInstance(node, orgs) });
  };
  // A retention box the server would refuse stops the save with a sentence naming it.
  const refused = () => {
    const found = problem();
    note.hidden = !found;
    setText(note, found);
    return Boolean(found);
  };
  saveInstance.addEventListener("click", () => {
    if (refused()) return;
    openFile("instance.yml", current, instanceYaml(draft), () => location.reload(), true);
  });
  lookInstance.addEventListener("click", () => {
    if (refused()) return;
    openFile("instance.yml", current, instanceYaml(draft), () => location.reload());
  });
}
