// Making or changing a key type in the GUI, as AWX's credential types: its fields, and what a
// run is given from them (files, environment variables, extra variables). The form only writes
// key-types/<name>.yml, through the code editor, which checks the templates and shows the
// change before saving.

// =============================================================================
// Imports
// =============================================================================

import { element, setText } from "./dom.js";
import { openEditor }       from "./editor.js";
import { inOrganization }   from "./orgs.js";
import { toYaml }           from "./yamlout.js";


// =============================================================================
// Constants
// =============================================================================

const SLUG  = /^[a-z0-9][a-z0-9-]{0,62}$/;
const FIELD = /^[a-z_][a-z0-9_]{0,39}$/;
const BUILT_IN = new Set(["ssh", "password", "become", "vault", "token"]);

export const KEY_TYPE_EXAMPLE = (name = "Example cloud") => `# A key type: the fields its keys hold, and what a run is given from them.
name: ${JSON.stringify(name)}
fields:
  token: { label: API token, required: true }

# description: What keys of this type open.
#
# More fields. Each may be secret (the default), multiline, required, or offer choices:
#   endpoint: { label: Endpoint, secret: false, required: true, help: "https://api.example.com" }
#   region:   { label: Region, secret: false, choices: [eu-west, us-east], default: eu-west }
#   key_file: { label: Client key, multiline: true }
#
# What a run gets, as templates over fields.<name> and files.<name>:
# inject:
#   files:                       # Private files, removed when the run ends.
#     config: |
#       [default]
#       token = {{ fields.token }}
#   env:                         # Environment variables (not PATH, ANSIBLE_*, LD_* and such).
#     EXAMPLE_CONFIG: "{{ files.config }}"
#   vars:                        # Extra variables; ones made from secret fields are masked.
#     example_token: "{{ fields.token }}"
`;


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

function tick(text, checked, change) {
  const box = element("input");
  box.type = "checkbox";
  box.checked = Boolean(checked);
  box.addEventListener("change", () => change(box.checked));
  const label = element("label", "tick");
  label.append(box, element("span", "", text));
  return label;
}

// The key type as the text of its file.
export function keyTypeYaml(kind) {
  const fields = Object.fromEntries(kind.fields.filter((item) => item.name).map((item) => [item.name, Object.fromEntries(Object.entries({
    label: item.label || item.name, help: item.help || undefined,
    secret: item.secret ? undefined : false, multiline: item.multiline || undefined,
    required: item.required || undefined, choices: item.choices?.length ? item.choices : undefined,
    default: item.default || undefined,
  }).filter(([, value]) => value !== undefined))]));
  const part = (rows) => Object.fromEntries(rows.filter((row) => row.name).map((row) => [row.name, row.text]));
  const inject = { files: part(kind.files), env: part(kind.env), vars: part(kind.vars) };
  return `${toYaml({
    name: kind.name, description: kind.description || undefined, fields,
    inject: Object.values(inject).some((rows) => Object.keys(rows).length) ? inject : undefined,
  })}\n`;
}


// =============================================================================
// Core logic
// =============================================================================

// Open the form in ``container``. ``kind`` is a type's view (with ``slug``), or null for a new
// one; ``folder`` is the organization's config folder.
export function openKeyTypeForm(container, organization, kind, folder, done) {
  const rows = (map) => Object.entries(map ?? {}).map(([name, text]) => ({ name, text }));
  const draft = {
    slug: kind?.slug ?? "", name: kind?.name ?? "", description: kind?.description ?? "",
    fields: (kind?.fields ?? [{ name: "token", label: "Token", secret: true, required: true }])
      .map((item) => ({ help: "", multiline: false, choices: [], default: "", ...item })),
    files: rows(kind?.inject.files), env: rows(kind?.inject.env), vars: rows(kind?.inject.vars),
  };
  const head   = element("div", "builder-head");
  const fields = element("div", "survey-cards");
  const addField = element("button", "button", "Add a field");
  const injects = element("div", "inject-parts");
  const note   = element("p", "small failed");
  note.hidden  = true;
  const save   = element("button", "button-primary", "Review and save");
  const text   = element("button", "button", kind ? "Edit the file as text" : "Start from an example");
  const quit   = element("button", "button", "Cancel");
  for (const button of [addField, save, text, quit]) button.type = "button";
  const actions = element("div", "form-actions");
  actions.append(save, text, quit);
  container.replaceChildren(head, element("h3", "section-title", "Fields"), fields, addField,
                            element("h3", "section-title", "What a run gets"),
                            element("p", "small muted", "Templates read fields.<name>, and files.<name> for a file's path."),
                            injects, note, actions);

  function drawHead() {
    const name = input(draft.name, "Example cloud");
    name.addEventListener("input", () => { draft.name = name.value; });
    const about = input(draft.description, "What keys of this type open");
    about.addEventListener("input", () => { draft.description = about.value; });
    head.replaceChildren(labelled("Name", name), labelled("Description", about));
    if (!kind) {
      const slug = input(draft.slug, "example-cloud");
      slug.addEventListener("input", () => { draft.slug = slug.value.trim(); });
      head.append(labelled("File name", slug, "Lowercase letters, digits and dashes; keys name it as their kind"));
    }
  }

  function drawFields() {
    fields.replaceChildren(...draft.fields.map((item, index) => {
      const card = element("div", "survey-card");
      const grid = element("div", "survey-fields");
      const name = input(item.name, "token");
      name.addEventListener("input", () => { item.name = name.value.trim(); });
      const label = input(item.label, "Token");
      label.addEventListener("input", () => { item.label = label.value; });
      const help = input(item.help, "A hint shown under the field");
      help.addEventListener("input", () => { item.help = help.value; });
      const choices = input((item.choices ?? []).join(", "), "Any value");
      choices.addEventListener("input", () => { item.choices = choices.value.split(",").map((part) => part.trim()).filter(Boolean); });
      const fallback = input(item.default, "None");
      fallback.addEventListener("input", () => { item.default = fallback.value; });
      const ticks = element("div", "ticks");
      ticks.append(tick("Secret", item.secret, (on) => { item.secret = on; }),
                   tick("Required", item.required, (on) => { item.required = on; }),
                   tick("Multiline", item.multiline, (on) => { item.multiline = on; }));
      grid.append(labelled("Field", name, "Lowercase letters, digits and _"), labelled("Label", label), labelled("Help", help),
                  labelled("Choices", choices, "Separated by commas"), labelled("Default", fallback), ticks);
      const moves = element("div", "survey-moves");
      const remove = element("button", "button", "Remove");
      remove.type = "button";
      remove.addEventListener("click", () => { draft.fields.splice(index, 1); drawFields(); });
      moves.append(remove);
      card.append(grid, moves);
      return card;
    }));
  }

  function drawPart(title, key, placeholder, multiline) {
    const part = element("section", "inject-part");
    const list = element("div", "inject-rows");
    const add  = element("button", "button", `Add ${title.toLowerCase().replace(/s$/, "")}`);
    add.type   = "button";
    const draw = () => list.replaceChildren(...draft[key].map((row, index) => {
      const line = element("div", "inject-row");
      const name = input(row.name, placeholder);
      name.setAttribute("aria-label", `${title} name`);
      name.addEventListener("input", () => { row.name = name.value.trim(); });
      const value = multiline ? element("textarea", "field mono") : element("input", "field mono");
      if (multiline) value.rows = 4;
      value.value = row.text;
      value.spellcheck = false;
      value.placeholder = multiline ? "token = {{ fields.token }}" : "{{ fields.token }}";
      value.setAttribute("aria-label", `${title}: ${row.name || "value"}`);
      value.addEventListener("input", () => { row.text = value.value; });
      const remove = element("button", "button", "Remove");
      remove.type = "button";
      remove.addEventListener("click", () => { draft[key].splice(index, 1); draw(); });
      line.append(name, value, remove);
      return line;
    }));
    add.addEventListener("click", () => { draft[key].push({ name: "", text: "" }); draw(); });
    draw();
    part.append(element("h4", "", title), list, add);
    return part;
  }

  function drawInjects() {
    injects.replaceChildren(drawPart("Files", "files", "config", true),
                            drawPart("Environment variables", "env", "EXAMPLE_TOKEN", false),
                            drawPart("Extra variables", "vars", "example_token", false));
  }

  function problem() {
    if (!kind && !SLUG.test(draft.slug)) return "Give the type a file name of lowercase letters, digits and dashes.";
    if (!kind && BUILT_IN.has(draft.slug)) return `“${draft.slug}” is a built-in kind; choose another file name.`;
    if (!draft.name.trim()) return "Give the type a name.";
    if (!draft.fields.length) return "A key type needs at least one field.";
    const bad = draft.fields.find((item) => !FIELD.test(item.name));
    if (bad) return `“${bad.name || "(empty)"}” is not a field name: lowercase letters, digits and _.`;
    return "";
  }

  async function review(fromForm) {
    note.hidden = true;
    const found = fromForm ? problem() : !kind && !SLUG.test(draft.slug) ? "Give the type a file name of lowercase letters, digits and dashes." : "";
    if (found) {
      note.hidden = false;
      setText(note, found);
      return;
    }
    const path = kind ? kind.file : `${folder}/key-types/${draft.slug}.yml`;
    const response = await fetch(inOrganization(`api/config/file?path=${encodeURIComponent(path)}`, organization));
    const file = response.ok ? await response.json() : { text: "", base: "" };
    openEditor(container, organization, { ...file, path }, (saved) => done(saved, draft.slug),
               fromForm ? keyTypeYaml(draft) : kind ? null : KEY_TYPE_EXAMPLE(draft.name || undefined));
  }

  addField.addEventListener("click", () => {
    draft.fields.push({ name: "", label: "", help: "", secret: true, required: false, multiline: false, choices: [], default: "" });
    drawFields();
  });
  save.addEventListener("click", () => review(true));
  text.addEventListener("click", () => review(false));
  quit.addEventListener("click", () => done(false));

  drawHead();
  drawFields();
  drawInjects();
}
