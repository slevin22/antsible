// Making or changing a credential's definition in the GUI: its kind, where its secret lives, and which
// fields always come from another credential. Never the secret itself, which the Credentials page's own form
// sets. A new credential gets a file of its own in credentials.d/; a credential already in credentials.yml is changed where
// it is, leaving the rest of that file as it was. Either way the change is reviewed first.

// =============================================================================
// Imports
// =============================================================================

import { element, setText, fillOptions } from "./dom.js";
import { choice, input, labelled, backBar } from "./forms.js";
import { openEditor }       from "./editor.js";
import { openExample }      from "./examples.js";
import { referencePicker }  from "./onepassword.js";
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

// The places Kept in offers: 1Password only while the server offers it, or for a credential
// already kept there, so editing one never moves it by itself.
export function placesFor(onepassword, stored = "") {
  return PLACES.filter(([id]) => id !== "op" || onepassword?.offered !== false || stored.startsWith("op://"));
}

function placeOf(stored) {
  if (stored.startsWith("op://")) return ["op", stored];
  if (stored.startsWith("file:")) return ["file", stored.slice(5)];
  if (stored.startsWith("env:")) return ["env", stored.slice(4)];
  return ["vault", ""];
}

// A credential's definition, as its file or its entry in credentials.yml holds it.
export function credentialDefinition(credential) {
  return {
    kind: credential.kind, description: credential.description || undefined,
    stored: credential.stored === "vault" ? undefined : credential.stored,
    links: Object.keys(credential.links).length ? credential.links : undefined,
  };
}

// ``text`` (credentials.yml) with the entry for ``name`` at ``line`` (1-based) replaced by
// ``definition`` (or left out, for null): the entry is that line and every following line
// indented deeper or blank.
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
  const written = definition === null ? [] : toYaml({ [name]: definition }).split("\n").filter((item) => item !== "").map((item) => indent + item);
  return [...lines.slice(0, start), ...written, ...lines.slice(end)].join("\n");
}


// =============================================================================
// Core logic
// =============================================================================

// Open the form in ``container``. ``credential`` is its view, or null for a new one; ``view`` is the
// Credentials page's whole reply (other credentials, kinds, the organization's folder).
// ``options.link`` ([field, target]) links one field and goes straight to the review.
export function openCredentialForm(container, organization, credential, view, done, options = {}) {
  const draft = { name: credential?.name ?? "", kind: credential?.kind ?? "ssh", description: credential?.description ?? "",
                  stored: credential?.stored_in ?? "vault", links: { ...(credential?.links ?? {}) } };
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
  const save  = element("button", "button-primary", "Save");
  const look  = element("button", "button", "Review the change");
  const text  = element("button", "button", "Edit as text");
  if (!credential) text.textContent = "Start from an example";
  const quit  = element("button", "button", "Cancel");
  for (const button of [save, look, text, quit]) button.type = "button";
  const actions = element("div", "form-actions");
  actions.append(save, look, text, quit);
  container.replaceChildren(backBar(() => done(false), "Leave without saving", credential ? `‹ ${credential.name}` : "‹ Credentials"), head, element("h3", "section-title", "Where its secret lives"), where,
                            element("h3", "section-title", "Fields from other credentials"),
                            element("p", "small muted", "A linked field is always read from the other credential, so one change updates both."),
                            links, note, actions);

  const fieldsOf = (kind) => (view.kinds[kind] ? [...view.kinds[kind].needs, ...view.kinds[kind].may_have] : []);

  function drawHead() {
    const parts = [];
    if (!credential) {
      const name = input(draft.name, "web-ssh");
      name.addEventListener("input", () => { draft.name = name.value.trim(); });
      parts.push(labelled("Name", name, "Letters, digits, dots and dashes", { required: true }));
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

  // The place chosen in Kept in, before anything is typed for it (an empty reference would read
  // as the vault otherwise).
  let chosenPlace = null;
  const firstStored = draft.stored ?? "";

  function drawWhere() {
    const [storedPlace, storedDetail] = placeOf(draft.stored);
    const place  = chosenPlace ?? storedPlace;
    const detail = place === storedPlace ? storedDetail : "";
    const kind = choice(placesFor(view.onepassword, firstStored), place);
    const value = input(detail, { vault: "", op: "op://Vault/Item/field", file: "/etc/antsible/secret", env: "WEB_TOKEN" }[place]);
    value.hidden = place === "vault";
    const update = () => {
      const typed = value.value.trim();
      draft.stored = { vault: "vault", op: typed, file: `file:${typed}`, env: `env:${typed}` }[kind.value];
    };
    kind.addEventListener("change", () => {
      chosenPlace  = kind.value;
      draft.stored = kind.value === "vault" ? "vault" : "";
      drawWhere();
    });
    value.addEventListener("input", update);
    const help = { vault: "Set it on the Credentials page once saved; it is sealed and never shown again.",
                   op: "A secret reference; the organization's 1Password token credential reads it.",
                   file: "A path starting with /", env: "Capital letters, digits and _" }[place];
    where.replaceChildren(labelled("Kept in", kind, help), ...(place === "vault" ? [] : [labelled(PLACES.find(([id]) => id === place)[1], value, "", { required: true })]));
    // In 1Password: choose the vault, item and field rather than typing the reference, once the
    // organization is connected.
    if (place === "op" && view.onepassword?.offered === false) {
      where.append(element("p", "small muted", "1Password is switched off on this server, so this secret is not read until it is switched on again."));
    } else if (place === "op" && view.onepassword?.connected) {
      where.append(referencePicker(organization, (reference) => {
        value.value = reference;
        update();
      }));
    } else if (place === "op") {
      where.append(element("p", "small muted", "Connect 1Password on the Credentials page to choose the vault, item and field from lists."));
    }
  }

  function drawLinks() {
    const others = view.credentials.filter((other) => other.name !== draft.name);
    const header = ["Field", "Comes from", "Its field"].map((title) => element("span", "small muted link-head", title));
    links.replaceChildren(...header, ...fieldsOf(draft.kind).flatMap((own) => {
      const target = draft.links[own] ?? "";
      const [name, field] = target.includes(".") ? target.split(".", 2) : [target, own];
      const from = choice([["", "Its own value"], ...others.map((other) => [other.name, other.name])], name);
      const fromField = choice([], field);
      const fill = () => {
        const other = others.find((item) => item.name === from.value);
        const fields = other ? fieldsOf(other.kind) : [];
        fillOptions(fromField, fields);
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
      fromField.setAttribute("aria-label", `${own}: the other credential's field`);
      return [element("span", "mono link-field", own), from, fromField];
    }));
  }

  // `direct` saves at once when nothing stands in the way (Save); without it the change is shown first.
  async function review(fromForm, direct = false) {
    note.hidden = true;
    if (!credential && !fromForm) {
      // A credential in credentials.d/ is named by its file, so the name is the file's.
      openExample(container, organization, {
        kind: "credential", name: NAME.test(draft.name) ? draft.name : "new-credential", pattern: NAME, explain: "letters, digits, dots and dashes",
        top: { kind: draft.kind }, place: (name) => `${view.folder}/credentials.d/${name}.yml`, done,
      });
      return;
    }
    const problem = !credential && !NAME.test(draft.name) ? "Give the credential a name of letters, digits, dots and dashes."
      : !credential && view.credentials.some((other) => other.name === draft.name) ? "There is already a credential with that name."
      : draft.stored === "" ? "Say where its secret is kept." : "";
    if (problem) {
      note.hidden = false;
      setText(note, problem);
      return;
    }
    const inCredentialsFile = Boolean(credential) && /\/credentials\.ya?ml$/.test(credential.file);
    const path = credential ? credential.file : `${view.folder}/credentials.d/${draft.name}.yml`;
    const response = await fetch(inOrganization(`api/config/file?path=${encodeURIComponent(path)}`, organization));
    const file = response.ok ? await response.json() : { text: "", base: "" };
    const definition = credentialDefinition(draft);
    const written = !fromForm ? null
      : inCredentialsFile ? spliceEntry(file.text, credential.line, credential.name, definition)
      : `${toYaml(definition)}\n`;
    openEditor(container, organization, { ...file, path }, (saved) => done(saved, draft.name), written, null,
               { review: fromForm, direct });
  }
  save.addEventListener("click", () => review(true, true));
  look.addEventListener("click", () => review(true));
  text.addEventListener("click", () => review(false));
  quit.addEventListener("click", () => done(false));

  drawHead();
  drawWhere();
  drawLinks();
  if (options.link) review(true);
}
