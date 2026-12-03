// The instance's own settings and its organizations, for instance administrators: the name
// shown in the bar, the organization runs belong to when they name none, and making a new
// organization. Each writes its file (instance.yml, orgs/<name>/org.yml) through the code
// editor, which checks the change against the whole config and shows it before saving.

// =============================================================================
// Imports
// =============================================================================

import { element, setText } from "./dom.js";
import { openEditor }       from "./editor.js";
import { EXAMPLES }         from "./examples.js";
import { inOrganization }   from "./orgs.js";
import { toYaml }           from "./yamlout.js";


// =============================================================================
// Constants
// =============================================================================

const SLUG = /^[a-z0-9][a-z0-9-]{0,62}$/;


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

export function newOrganizationYaml(organization) {
  return `${toYaml({ name: organization.name, description: organization.description || undefined, members: [] })}\n`;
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
             "Runs older than this are removed, with what they left"),
    labelled("Keep at most (runs per project)", number(draft.retention.runs.keep, "No limit", (value) => { draft.retention.runs.keep = value; }),
             "A project may set its own in its settings"),
    labelled("Keep the activity log for (days)", number(draft.retention.activity.days, "Forever", (value) => { draft.retention.activity.days = value; }),
             "At least 30, so the audit trail cannot be quietly emptied"));
  const saveInstance = element("button", "button", "Review and save instance.yml");
  saveInstance.type = "button";

  const listing = element("div", "chips");
  listing.append(...orgs.organizations.map((item) => {
    const link = element("a", "chip", item.name);
    link.href  = `people.html${inOrganization("", item.slug)}`;
    return link;
  }));
  const fresh = { slug: "", name: "", description: "" };
  const newOrg = element("div", "builder-head");
  const slug = input("", "operations");
  slug.addEventListener("input", () => { fresh.slug = slug.value.trim(); });
  const title = input("", "Operations");
  title.addEventListener("input", () => { fresh.name = title.value.trim(); });
  const about = input("", "What it looks after");
  about.addEventListener("input", () => { fresh.description = about.value; });
  newOrg.append(labelled("Folder name", slug, "Lowercase letters, digits and dashes"), labelled("Name", title), labelled("Description", about));
  const make = element("button", "button", "Review and create");
  make.type = "button";
  const example = element("button", "button", "Start from an example");
  example.type = "button";
  const makeActions = element("div", "form-actions");
  makeActions.append(make, example);
  const note = element("p", "small failed");
  note.hidden = true;
  const editor = element("div", "builder");
  editor.hidden = true;

  const parts = [element("h3", "section-title", "This instance"), settings,
                 element("h3", "section-title", "How long things are kept"), keeping,
                 element("p", "small muted", "A sweep applies these once a day and notes what it removed in each organization's activity log."),
                 saveInstance,
                 element("h3", "section-title", "Organizations"), listing,
                 element("p", "small muted", "Each is a folder under orgs/. Add people and grants on its People page."),
                 newOrg, makeActions, note, editor];
  node.replaceChildren(...parts);

  const openFile = (path, file, text, after) => {
    for (const part of parts.slice(0, -1)) part.hidden = true;
    editor.hidden = false;
    openEditor(editor, anyOrganization, { ...file, path }, async (saved) => {
      if (saved) after();
      else drawInstance(node, orgs);
    }, text);
  };
  saveInstance.addEventListener("click", () => {
    openFile("instance.yml", current, instanceYaml(draft), () => location.reload());
  });
  const create = (fromExample) => {
    note.hidden = true;
    const problem = !SLUG.test(fresh.slug) ? "Give it a folder name of lowercase letters, digits and dashes."
      : orgs.organizations.some((item) => item.slug === fresh.slug) ? "There is already an organization in that folder."
      : !fresh.name ? "Give it a name." : "";
    if (problem) {
      note.hidden = false;
      setText(note, problem);
      return;
    }
    openFile(`orgs/${fresh.slug}/org.yml`, { text: "", base: "" },
             fromExample ? EXAMPLES.organization({ name: fresh.name }) : newOrganizationYaml(fresh),
             () => { location.href = `people.html${inOrganization("", fresh.slug)}`; });
  };
  make.addEventListener("click", () => create(false));
  example.addEventListener("click", () => create(true));
}
