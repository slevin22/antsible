// The instance's own settings, for instance administrators: the name shown in the bar, the
// organization runs belong to when they name none, and how long things are kept. They are
// written to instance.yml through the code editor, which checks the change against the whole
// config and shows it before saving. Organizations have their own page, under Oversight.

// =============================================================================
// Imports
// =============================================================================

import { element }          from "./dom.js";
import { input, labelled }  from "./forms.js";
import { openEditor }       from "./editor.js";
import { inOrganization }   from "./orgs.js";
import { toYaml }           from "./yamlout.js";


// =============================================================================
// Helpers
// =============================================================================

const whole = (text) => (/^\d+$/.test(text.trim()) ? Number(text.trim()) : undefined);

export function instanceYaml(instance) {
  const defined = (values) => Object.fromEntries(Object.entries(values).filter(([, value]) => value !== undefined));
  const runs = defined({ days: instance.retention?.runs?.days, keep: instance.retention?.runs?.keep });
  const activity = defined({ days: instance.retention?.activity?.days });
  return `${toYaml({
    name: instance.name || undefined, default_organization: instance.default_organization || undefined,
    retention: { runs, activity },
  })}\n`;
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
  const draft = { name: orgs.instance, default_organization: orgs.default_organization ?? "",
                  retention: structuredClone(orgs.retention ?? {}) };
  draft.retention.runs ??= {};
  draft.retention.activity ??= {};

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
  const number = (value, placeholder, change) => {
    const box = input(value ?? "", placeholder);
    box.inputMode = "numeric";
    box.addEventListener("input", () => change(whole(box.value)));
    return box;
  };
  keeping.append(
    labelled("Keep runs for (days)", number(draft.retention.runs.days, "Forever", (value) => { draft.retention.runs.days = value; }),
             "Runs older than this are removed, with what they left. 0 or empty: forever"),
    labelled("Keep at most (runs per project)", number(draft.retention.runs.keep, "No limit", (value) => { draft.retention.runs.keep = value; }),
             "A project may set its own in its settings. 0 or empty: no limit"),
    labelled("Keep the activity log for (days)", number(draft.retention.activity.days, "Forever", (value) => { draft.retention.activity.days = value; }),
             "At least 30, so the audit trail cannot be quietly emptied. 0 or empty: forever"));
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
                 instanceActions, editor];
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
  saveInstance.addEventListener("click", () => {
    openFile("instance.yml", current, instanceYaml(draft), () => location.reload(), true);
  });
  lookInstance.addEventListener("click", () => {
    openFile("instance.yml", current, instanceYaml(draft), () => location.reload());
  });
}
