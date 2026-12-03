// Making or changing a key's definition in the GUI: its kind, where its secret lives, and which
// fields always come from another key. Never the secret itself, which the Keys page's own form
// sets. A new key gets a file of its own in keys.d/; a key already in keys.yml is changed where
// it is, leaving the rest of that file as it was. Either way the change is reviewed first.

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

const NAME   = /^[A-Za-z0-9][A-Za-z0-9_.-]{0,62}$/;
const PLACES = [["vault", "Antsible's vault"], ["op", "1Password"], ["file", "A file on the server"],
                ["env", "An environment variable on the server"]];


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

function placeOf(stored) {
  if (stored.startsWith("op://")) return ["op", stored];
  if (stored.startsWith("file:")) return ["file", stored.slice(5)];
  if (stored.startsWith("env:")) return ["env", stored.slice(4)];
  return ["vault", ""];
}

// A key's definition, as its file or its entry in keys.yml holds it.
export function keyDefinition(key) {
  return {
    kind: key.kind, description: key.description || undefined,
    stored: key.stored === "vault" ? undefined : key.stored,
    links: Object.keys(key.links).length ? key.links : undefined,
  };
}

// ``text`` (keys.yml) with the entry for ``name`` at ``line`` (1-based) replaced by
// ``definition``: the entry is that line and every following line indented deeper or blank.
export function spliceEntry(text, line, name, definition) {
  const lines  = text.split("\n");
  const named  = (item) => new RegExp(`^\\s*["']?${name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}["']?\\s*:`).test(item);
  // The line given may be the entry's first field; its name is on that line or above it.
  let start = Math.min(line - 1, lines.length - 1);
  while (start > 0 && !named(lines[start])) start -= 1;
  const indent = lines[start].match(/^\s*/)[0];
  let end = start + 1;
  while (end < lines.length && (lines[end].trim() === "" || lines[end].match(/^\s*/)[0].length > indent.length)) end += 1;
  while (end > start + 1 && lines[end - 1].trim() === "") end -= 1;
  const written = toYaml({ [name]: definition }).split("\n").filter((item) => item !== "").map((item) => indent + item);
  return [...lines.slice(0, start), ...written, ...lines.slice(end)].join("\n");
}


// =============================================================================
// Core logic
// =============================================================================

// Open the form in ``container``. ``key`` is its view, or null for a new one; ``view`` is the
// Keys page's whole reply (other keys, kinds, the organization's folder).
// ``options.link`` ([field, target]) links one field and goes straight to the review.
export function openKeyForm(container, organization, key, view, done, options = {}) {
  const draft = { name: key?.name ?? "", kind: key?.kind ?? "ssh", description: key?.description ?? "",
                  stored: key?.stored_in ?? "vault", links: { ...(key?.links ?? {}) } };
  if (options.link) {
    const [own, target] = options.link;
    if (target) draft.links[own] = target;
    else delete draft.links[own];
  }
  const head  = element("div", "builder-head");
  const where = element("div", "builder-head");
  const links = element("div", "link-table");
  const note  = element("p", "small failed");
  note.hidden = true;
  const save  = element("button", "button-primary", "Review and save");
  const text  = element("button", "button", "Edit the file as text");
  if (!key) text.textContent = "Start from an example";
  const quit  = element("button", "button", "Cancel");
  for (const button of [save, text, quit]) button.type = "button";
  const actions = element("div", "form-actions");
  actions.append(save, text, quit);
  container.replaceChildren(head, element("h3", "section-title", "Where its secret lives"), where,
                            element("h3", "section-title", "Fields from other keys"),
                            element("p", "small muted", "A linked field is always read from the other key, so one change updates both."),
                            links, note, actions);

  const fieldsOf = (kind) => (view.kinds[kind] ? [...view.kinds[kind].needs, ...view.kinds[kind].may_have] : []);

  function drawHead() {
    const parts = [];
    if (!key) {
      const name = input(draft.name, "web-ssh");
      name.addEventListener("input", () => { draft.name = name.value.trim(); });
      parts.push(labelled("Name", name, "Letters, digits, dots and dashes"));
    }
    const kind = choice(Object.entries(view.kinds).map(([slug, about]) => [slug, about.builtin ? about.name : `${about.name} (${slug})`]), draft.kind);
    kind.addEventListener("change", () => {
      draft.kind = kind.value;
      const allowed = fieldsOf(draft.kind);
      for (const own of Object.keys(draft.links)) if (!allowed.includes(own)) delete draft.links[own];
      drawLinks();
    });
    const about = input(draft.description, "What it opens, in a sentence");
    about.addEventListener("input", () => { draft.description = about.value; });
    parts.push(labelled("Kind", kind), labelled("Description", about));
    head.replaceChildren(...parts);
  }

  function drawWhere() {
    const [place, detail] = placeOf(draft.stored);
    const kind = choice(PLACES, place);
    const value = input(detail, { vault: "", op: "op://Vault/Item/field", file: "/etc/antsible/secret", env: "WEB_TOKEN" }[place]);
    value.hidden = place === "vault";
    const update = () => {
      const typed = value.value.trim();
      draft.stored = { vault: "vault", op: typed, file: `file:${typed}`, env: `env:${typed}` }[kind.value];
    };
    kind.addEventListener("change", () => { draft.stored = kind.value === "vault" ? "vault" : ""; drawWhere(); });
    value.addEventListener("input", update);
    const help = { vault: "Set it on the Keys page once saved; it is sealed and never shown again.",
                   op: "A secret reference; the organization's 1Password token key reads it.",
                   file: "A path starting with /", env: "Capital letters, digits and _" }[place];
    where.replaceChildren(labelled("Kept in", kind, help), ...(place === "vault" ? [] : [labelled(PLACES.find(([id]) => id === place)[1], value)]));
  }

  function drawLinks() {
    const others = view.keys.filter((other) => other.name !== draft.name);
    const header = ["Field", "Comes from", "Its field"].map((title) => element("span", "small muted link-head", title));
    links.replaceChildren(...header, ...fieldsOf(draft.kind).flatMap((own) => {
      const target = draft.links[own] ?? "";
      const [name, field] = target.includes(".") ? target.split(".", 2) : [target, own];
      const from = choice([["", "Its own value"], ...others.map((other) => [other.name, other.name])], name);
      const fromField = choice([], field);
      const fill = () => {
        const other = others.find((item) => item.name === from.value);
        const fields = other ? fieldsOf(other.kind) : [];
        fromField.replaceChildren(...fields.map((item) => { const option = element("option", "", item); option.value = item; return option; }));
        fromField.value = fields.includes(field) ? field : fields.includes(own) ? own : fields[0] ?? "";
        fromField.disabled = !other;
      };
      const update = () => {
        if (!from.value) delete draft.links[own];
        else draft.links[own] = fromField.value === own ? from.value : `${from.value}.${fromField.value}`;
      };
      from.addEventListener("change", () => { fill(); update(); });
      fromField.addEventListener("change", update);
      fill();
      from.setAttribute("aria-label", `${own} comes from`);
      fromField.setAttribute("aria-label", `${own}: the other key's field`);
      return [element("span", "mono link-field", own), from, fromField];
    }));
  }

  async function review(fromForm) {
    note.hidden = true;
    const problem = !key && !NAME.test(draft.name) ? "Give the key a name of letters, digits, dots and dashes."
      : !key && view.keys.some((other) => other.name === draft.name) ? "There is already a key with that name."
      : draft.stored === "" ? "Say where its secret is kept." : "";
    if (problem) {
      note.hidden = false;
      setText(note, problem);
      return;
    }
    const inKeysFile = Boolean(key) && /\/keys\.ya?ml$/.test(key.file);
    const path = key ? key.file : `${view.folder}/keys.d/${draft.name}.yml`;
    const response = await fetch(inOrganization(`api/config/file?path=${encodeURIComponent(path)}`, organization));
    const file = response.ok ? await response.json() : { text: "", base: "" };
    const definition = keyDefinition(draft);
    const written = !fromForm ? (key ? null : EXAMPLES.key({ kind: draft.kind }))
      : inKeysFile ? spliceEntry(file.text, key.line, key.name, definition)
      : `${toYaml(definition)}\n`;
    openEditor(container, organization, { ...file, path }, (saved) => done(saved, draft.name), written);
  }
  save.addEventListener("click", () => review(true));
  text.addEventListener("click", () => review(false));
  quit.addEventListener("click", () => done(false));

  drawHead();
  drawWhere();
  drawLinks();
  if (options.link) review(true);
}
