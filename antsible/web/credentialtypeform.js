// Making or changing a credential type in the GUI, as AWX's credential types: its fields, and what a
// run is given from them (files, environment variables, extra variables). The form only writes
// credential-types/<name>.yml, through the code editor, which checks the templates and shows the
// change before saving.

// =============================================================================
// Imports
// =============================================================================

import { element, setText }                           from "./dom.js";
import { backBar, folderFollows, folderName, input, labelled, pointAtMissing, tick } from "./forms.js";
import { openEditor }                                 from "./editor.js";
import { openExample }                                from "./examples.js";
import { inOrganization }                             from "./orgs.js";
import { pickMany }                                   from "./pickmany.js";
import { toYaml }                                     from "./yamlout.js";


// =============================================================================
// Constants
// =============================================================================

const SLUG  = /^[a-z0-9][a-z0-9_-]{0,62}$/;
const FIELD = /^[a-z_][a-z0-9_]{0,39}$/;
const BUILT_IN = new Set(["ssh", "password", "become", "vault", "token"]);


// =============================================================================
// Helpers
// =============================================================================

// The credential type as the text of its file.
export function credentialTypeYaml(kind) {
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
export function openCredentialTypeForm(container, organization, kind, folder, done) {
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
  const save   = element("button", "button-primary", "Save");
  const look   = element("button", "button", "Review the change");
  const text   = element("button", "button", kind ? "Edit as text" : "Start from an example");
  const quit   = element("button", "button", "Cancel");
  for (const button of [addField, save, look, text, quit]) button.type = "button";
  const actions = element("div", "form-actions");
  actions.append(save, look, text, quit);
  container.replaceChildren(backBar(() => done(false), "Leave without saving", kind ? `‹ ${kind.name ?? draft.name}` : "‹ Credentials"), head, element("h3", "section-title", "Fields"), fields, addField,
                            element("h3", "section-title", "What a run gets"),
                            element("p", "small muted", "Templates read fields.<name>, and files.<name> for a file's path."),
                            injects, note, actions);

  function drawHead() {
    const name = input(draft.name, "Example cloud");
    name.addEventListener("input", () => { draft.name = name.value; });
    const about = input(draft.description, "What credentials of this type open");
    about.addEventListener("input", () => { draft.description = about.value; });
    head.replaceChildren(labelled("Name", name, "", { required: true }), labelled("Description", about));
    if (!kind) {
      const slug = folderName(input(draft.slug, "example_cloud"));
      slug.addEventListener("input", () => { draft.slug = slug.value.trim(); });
      folderFollows(name, slug);
      head.append(labelled("File name", slug, "Lowercase letters, digits, dashes and underscores; credentials name it as their kind", { required: true }));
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
      // Each choice is one line of text up to 200 long (config/kinds.py); typed, never from a list.
      const choices = pickMany({
        options: [], chosen: item.choices ?? [], change: (list) => { item.choices = list; },
        placeholder: "Any value; type a choice and press Enter", label: "Add a choice",
        free: (typed) => (typed.length <= 200 || "At most 200 characters"),
      });
      const fallback = input(item.default, "None");
      fallback.addEventListener("input", () => { item.default = fallback.value; });
      const ticks = element("div", "ticks");
      ticks.append(tick("Secret", item.secret, (on) => { item.secret = on; }),
                   tick("Required", item.required, (on) => { item.required = on; }),
                   tick("Multiline", item.multiline, (on) => { item.multiline = on; }));
      grid.append(labelled("Field", name, "Lowercase letters, digits and _", { required: true }), labelled("Label", label), labelled("Help", help),
                  labelled("Choices", choices, "Empty allows any value"), labelled("Default", fallback), ticks);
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
    if (!kind && !SLUG.test(draft.slug)) return "Give the type a file name of lowercase letters, digits, dashes and underscores.";
    if (!kind && BUILT_IN.has(draft.slug)) return `“${draft.slug}” is a built-in kind; choose another file name.`;
    if (!draft.name.trim()) return "Give the type a name.";
    if (!draft.fields.length) return "A credential type needs at least one field.";
    const bad = draft.fields.find((item) => !FIELD.test(item.name));
    if (bad) return `“${bad.name || "(empty)"}” is not a field name: lowercase letters, digits and _.`;
    return "";
  }

  // `direct` saves at once when nothing stands in the way (Save); without it the change is shown first.
  async function review(fromForm, direct = false) {
    note.hidden = true;
    if (!kind && !fromForm) {
      openExample(container, organization, {
        kind: "credential-type", name: SLUG.test(draft.slug) && !BUILT_IN.has(draft.slug) ? draft.slug : "",
        top: { name: draft.name }, place: (name) => `${folder}/credential-types/${name}.yml`, done,
      });
      return;
    }
    const found = fromForm ? problem() : "";
    if (found) {
      note.hidden = false;
      setText(note, found);
      pointAtMissing(container);
      return;
    }
    const path = kind ? kind.file : `${folder}/credential-types/${draft.slug}.yml`;
    const response = await fetch(inOrganization(`api/config/file?path=${encodeURIComponent(path)}`, organization));
    const file = response.ok ? await response.json() : { text: "", base: "" };
    openEditor(container, organization, { ...file, path }, (saved) => done(saved, draft.slug),
               fromForm ? credentialTypeYaml(draft) : null, null, { review: fromForm, direct });
  }

  addField.addEventListener("click", () => {
    draft.fields.push({ name: "", label: "", help: "", secret: true, required: false, multiline: false, choices: [], default: "" });
    drawFields();
  });
  save.addEventListener("click", () => review(true, true));
  look.addEventListener("click", () => review(true));
  text.addEventListener("click", () => review(false));
  quit.addEventListener("click", () => done(false));

  drawHead();
  drawFields();
  drawInjects();
}
