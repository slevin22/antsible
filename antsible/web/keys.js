// The Keys page: an organization's keys, whether each secret is set, and a write-only form for
// setting or removing one. Secrets typed here go to the server once and are never shown again,
// stored nowhere in the browser, and cleared from the form as soon as they are sent.

// =============================================================================
// Imports
// =============================================================================

import { drawBackdrops }                                     from "./backdrop.js";
import { element, setText, pageParts, say, sayProblem, emptyState }                  from "./dom.js";
import { listRow, markCurrent }                              from "./listrow.js";
import { drawTree, treeOf }                                  from "./tree.js";
import { openKeyTypeForm }                                   from "./keytypeform.js";
import { pickLink }                                          from "./linkpicker.js";
import { readFile }                                          from "./filereview.js";
import { openKeyForm, spliceEntry }                          from "./keyform.js";
import { drawNavbar }                                        from "./navbar.js";
import { wireNewMenu }                                       from "./newmenu.js";
import { chosenOrganization, inOrganization, readOrganizations } from "./orgs.js";
import { reviewRemoval }                                     from "./removal.js";
import { goToLogin, send }                                   from "./session.js";
import { statusShape }                                       from "./shapes.js";
import { startPanels }                                       from "./panels.js";
import { plural, dateText }                                            from "./format.js";


// =============================================================================
// Constants
// =============================================================================

const page = pageParts(["vault-status", "vault-closed", "keys", "key-name", "key-kind", "key-about", "key-state",
   "secret-form", "secret-fields", "form-problem", "save", "remove", "confirm-remove",
   "confirm-text", "confirm-yes", "confirm-no", "new-open", "new-menu", "new-key", "edit-key", "key-form", "types", "new-type", "edit-type", "type-detail", "delete-key"]);

let organization = "";
let keys         = [];
let view         = null;


// =============================================================================
// Helpers
// =============================================================================

function chosenType() {
  const wanted = decodeURIComponent(location.hash.slice(1));
  return wanted.startsWith("type:") && view?.kinds[wanted.slice(5)] ? { slug: wanted.slice(5), ...view.kinds[wanted.slice(5)] } : null;
}

function chosenKey() {
  const name = decodeURIComponent(location.hash.slice(1));
  return keys.find((key) => key.name === name) ?? null;
}

function linkedText(key) {
  const links = Object.entries(key.linked ?? {});
  if (!links.length) return "";
  return ` ${links.map(([own, from]) => `Its ${own} is always the one in ${from}`).join("; ")}.`;
}

function setDescription(key) {
  const linked = linkedText(key);
  if (key.stored_in.startsWith("op://")) return `Its secret is kept in 1Password, at ${key.stored_in}, and read once per run.${linked}`;
  if (key.stored_in !== "vault") return `Its secret is kept on the server, in ${key.stored_in}.${linked}`;
  if (!key.set) return (key.needs.length ? "No secret is stored yet." : "Nothing to store here.") + linked;
  const when = dateText(key.set.at);
  return `Secret stored (${key.set.fields.join(", ")}), set by ${key.set.by} on ${when}.${linked}`;
}

function showProblem(text, body = null) {
  if (body?.help) sayProblem(page["form-problem"], body);
  else say(page["form-problem"], text);
}


// =============================================================================
// Drawing
// =============================================================================

function keyRow(key) {
  const mark  = key.stored_in !== "vault" ? "skipped" : key.set ? "ok" : null;
  const where = key.stored_in !== "vault" ? "on the server" : key.set ? "set" : "not set";
  return listRow({ href: `#${encodeURIComponent(key.name)}`, data: { name: key.name }, name: key.name,
                   detail: key.description, end: where, mark: statusShape(mark),
                   title: key.description || `${key.name}: ${kindName(key.kind)}, ${where}` });
}

const kindName   = (kind) => view?.kinds[kind]?.name ?? kind;
const typeFields = (kind) => view?.kinds[kind]?.fields ?? [];

// One secret field, as its type describes it: a list for choices, a box for long text, and
// hidden typing for secrets.
function field(spec, needed) {
  const label = element("label", "form-field");
  let input;
  if (spec.choices?.length) {
    input = element("select", "field");
    for (const option of ["", ...spec.choices]) {
      const item = element("option", "", option || (needed ? "Choose…" : "None"));
      item.value = option;
      input.append(item);
    }
    input.value = spec.default ?? "";
  } else if (spec.multiline) {
    input = element("textarea", "field");
    input.rows = 8;
  } else {
    input = element("input", "field");
    input.type = spec.secret ? "password" : "text";
    if (spec.default) input.placeholder = spec.default;
  }
  input.name = spec.name;
  input.spellcheck = false;
  input.autocomplete = spec.secret ? "new-password" : "off";
  input.required = needed;
  label.append(element("span", "name", `${spec.label || spec.name}${needed ? "" : " (optional)"}`), input);
  if (spec.help) label.append(element("span", "help", spec.help));
  if (spec.secret && !spec.multiline && !spec.choices?.length) return withGenerate(label, input);
  return label;
}

// A secret field with Generate: a strong random value, shown so it can be copied before saving.
function withGenerate(label, input) {
  const holder = element("div", "generate-field");
  const make = element("button", "button", "Generate");
  make.type = "button";
  make.title = "Fill in a strong random secret (24 characters)";
  make.addEventListener("click", () => {
    const bytes = crypto.getRandomValues(new Uint8Array(18));
    input.value = btoa(String.fromCharCode(...bytes)).replaceAll("+", "-").replaceAll("/", "_");
    input.type = "text";
    input.select();
  });
  holder.append(label, make);
  return holder;
}

// A field and, for those who may change the key, a way to link it to another key's field.
function fieldRow(key, spec, needed) {
  const row = element("div", "secret-field");
  row.append(field(spec, needed));
  if (key.can_edit) row.append(linkButton(key, spec.name, "Link…"));
  return row;
}

function linkButton(key, name, text) {
  const button = element("button", "button link-button", text);
  button.type = "button";
  button.title = "Read this field from another key instead";
  button.addEventListener("click", async () => {
    const others = keys.filter((other) => other.name !== key.name && !Object.keys(other.links ?? {}).length);
    const chosen = await pickLink(name, others, (other) => typeFields(other.kind), key.links?.[name] ?? "");
    if (chosen !== null) openForm(key, { link: [name, chosen] });
  });
  return button;
}

// Fields this key links from other keys, each with a way to change or undo the link.
function linkedRows(key) {
  return Object.entries(key.linked ?? {}).map(([own, from]) => {
    const row  = element("div", "secret-field linked-field");
    const spec = typeFields(key.kind).find((item) => item.name === own) ?? { label: own };
    const text = element("div", "form-field");
    text.append(element("span", "name", spec.label || own), element("span", "small muted", `Always read from ${from}`));
    row.append(text);
    if (key.can_edit) row.append(linkButton(key, own, "Change link…"));
    return row;
  });
}

// Optional fields not shown yet, offered from the type's template.
function addFieldControl(key, optional, holder) {
  const shown = new Set(key.set?.fields ?? []);
  const hidden = optional.filter((spec) => !shown.has(spec.name));
  if (!hidden.length) return null;
  const pick = element("select", "field");
  pick.setAttribute("aria-label", "Field to add");
  for (const spec of hidden) {
    const option = element("option", "", spec.label || spec.name);
    option.value = spec.name;
    pick.append(option);
  }
  const add = element("button", "button", "Add a field");
  add.type = "button";
  const line = element("div", "add-field");
  line.append(pick, add);
  add.addEventListener("click", () => {
    const spec = hidden.find((item) => item.name === pick.value);
    holder.insertBefore(fieldRow(key, spec, false), line);
    pick.querySelector(`option[value="${CSS.escape(spec.name)}"]`).remove();
    if (!pick.options.length) line.remove();
  });
  return line;
}

function typeRow(slug, kind) {
  const used = keys.filter((key) => key.kind === slug).length;
  return listRow({ href: `#type:${encodeURIComponent(slug)}`, data: { type: slug }, name: kind.name,
                   detail: `${kind.builtin ? "Built in" : slug} · ${plural(used, "key")}`,
                   mark: statusShape(kind.builtin ? "skipped" : "ok"),
                   title: kind.builtin ? `${kind.name}, built in` : `${kind.name}, defined in this organization` });
}

function drawType(kind) {
  setText(page["key-name"], kind.name);
  setText(page["key-kind"], kind.builtin ? "Built-in key type" : `Key type · ${kind.file}`);
  page["edit-type"].hidden = page["delete-key"].hidden = kind.builtin || !view.can_create;
  page["delete-key"].title = `Delete the key type ${kind.name}: shows what would be removed first`;
  const facts = element("dl", "facts");
  const add = (term, value) => { if (value) facts.append(element("dt", "", term), element("dd", "", value)); };
  add("About", kind.description);
  const table = element("table", "type-fields");
  const head = element("tr");
  head.append(...["Field", "Label", "Required", "Secret"].map((title) => element("th", "", title)));
  table.append(head, ...kind.fields.map((item) => {
    const row = element("tr");
    row.append(element("td", "mono", item.name), element("td", "", item.label),
               element("td", "", item.required ? "Yes" : "No"), element("td", "", item.secret ? "Yes" : "No"));
    return row;
  }));
  const parts = [facts, element("h3", "section-title", "Fields"), table];
  const inject = kind.inject;
  for (const [title, map] of [["Files", inject.files], ["Environment variables", inject.env], ["Extra variables", inject.vars]]) {
    if (!Object.keys(map).length) continue;
    const list = element("dl", "facts mono");
    for (const [name, text] of Object.entries(map)) list.append(element("dt", "", name), element("dd", "inject-text", text));
    parts.push(element("h3", "section-title", title), list);
  }
  if (kind.builtin) parts.push(element("p", "small muted", "Antsible hands built-in kinds to a run itself: SSH keys through an agent, passwords as Ansible's own variables, vault passwords as a file."));
  const users = keys.filter((key) => key.kind === kind.slug);
  if (users.length) {
    const chips = element("div", "chips");
    chips.append(...users.map((key) => { const link = element("a", "chip", key.name); link.href = `#${encodeURIComponent(key.name)}`; return link; }));
    parts.push(element("h3", "section-title", "Keys of this type"), chips);
  }
  page["type-detail"].replaceChildren(...parts);
  page["type-detail"].hidden = false;
}

function drawKey() {
  markCurrent(page.types, "type", location.hash.startsWith("#type:") ? decodeURIComponent(location.hash.slice(6)) : null);
  page["type-detail"].hidden = true;
  page["edit-type"].hidden = true;
  const kind = chosenType();
  if (kind) {
    markCurrent(page.keys, "name", null);
    page["key-form"].hidden = true;
    page["key-form"].replaceChildren();
    page["secret-form"].hidden = true;
    page["confirm-remove"].hidden = true;
    page["edit-key"].hidden = true;
    for (const id of ["key-about", "key-state"]) setText(page[id], "");
    drawType(kind);
    return;
  }
  const key = chosenKey();
  markCurrent(page.keys, "name", key?.name);
  page["confirm-remove"].hidden = true;
  page["key-form"].hidden = true;
  page["key-form"].replaceChildren();
  for (const id of ["key-about", "key-state"]) page[id].hidden = false;
  page["edit-key"].hidden = page["delete-key"].hidden = !key?.can_edit;
  if (key) page["delete-key"].title = `Delete the key ${key.name}, with its secret: shows what would be removed first`;
  showProblem(null);
  if (!key) {
    setText(page["key-name"], keys.length ? "Choose a key" : "No keys yet");
    for (const id of ["key-kind", "key-about", "key-state"]) setText(page[id], "");
    page["secret-form"].hidden = true;
    return;
  }
  setText(page["key-name"], key.name);
  setText(page["key-kind"], kindName(key.kind));
  setText(page["key-about"], key.description);
  setText(page["key-state"], setDescription(key));
  page["secret-form"].hidden = !key.can_change || !(key.needs.length + key.may_have.length);
  const specs    = typeFields(key.kind);
  const specOf   = (name) => specs.find((item) => item.name === name) ?? { name, label: name, secret: true };
  const optional = key.may_have.map(specOf);
  const shown    = new Set(key.set?.fields ?? []);
  const holder   = page["secret-fields"];
  holder.replaceChildren(...key.needs.map((name) => fieldRow(key, specOf(name), true)),
                         ...optional.filter((spec) => shown.has(spec.name)).map((spec) => fieldRow(key, spec, false)),
                         ...linkedRows(key));
  const adder = addFieldControl(key, optional, holder);
  if (adder) holder.append(adder);
  page.save.textContent = key.set ? "Replace secret" : "Save secret";
  page.remove.hidden    = !key.set;
}

function drawKeys(reply) {
  const { vault } = reply;
  view = reply;
  keys = reply.keys;
  page["new-key"].hidden = !reply.can_create;
  page["new-type"].hidden = !reply.can_create;
  page.types.replaceChildren(...Object.entries(reply.kinds).map(([slug, kind]) => typeRow(slug, kind)));
  setText(page["vault-status"], vault.open ? `Vault open, master key from ${vault.source}.`
                                           : "Vault closed: no master key.");
  page["vault-closed"].hidden = vault.open;
  // Keys by their type, as folders that fold.
  page.keys.replaceChildren(...(keys.length
    ? drawTree(treeOf(keys, (key) => [kindName(key.kind)]), keyRow, { storage: "antsible-keys-closed" })
    : [emptyState("No keys yet. Make one with New key, or list them in the organization's keys.yml.", "keys/making-a-key")]));
  drawKey();
}


// =============================================================================
// Changing
// =============================================================================

function valuesOf(form) {
  const values = {};
  for (const input of form.querySelectorAll("[name]")) {
    if (input.value) values[input.name] = input.value;
  }
  return values;
}

function clear(form) {
  for (const input of form.querySelectorAll("[name]")) input.value = "";
}

async function change(path, body) {
  const result = await send(path, { org: organization, ...body });
  if (result.status === 403 && result.body.sign_in_again) {
    showProblem(`${result.body.error} Taking you to sign in…`);
    setTimeout(() => goToLogin(`keys.html${location.search}`), 1500);
    return false;
  }
  if (!result.ok) {
    showProblem(result.body.error ?? `The server said ${result.status}.`, result.body);
    // A secret people type every day: administrators may keep it anyway, knowingly.
    if (result.body.may_override) {
      const anyway = element("button", "button small-button", "Save anyway");
      anyway.type  = "button";
      anyway.title = "Keep this secret although people type it; anyone typing it will be counted as guessing";
      anyway.addEventListener("click", async () => {
        anyway.disabled = true;
        if (await change(path, { ...body, override: true })) {
          showProblem(null);
          await load();
        }
      });
      page["form-problem"].append(" ", anyway);
    }
    return false;
  }
  return result.body ?? true;
}

async function save(event) {
  event.preventDefault();
  const key    = chosenKey();
  const values = valuesOf(page["secret-form"]);
  clear(page["secret-form"]);
  const saved = key ? await change("api/keys/set", { name: key.name, values }) : false;
  if (saved) {
    await load();
    // A secret that is part of a host name is saved, with a word that it is easy to guess.
    if (saved.warning) showProblem(saved.warning);
  }
}

function askToRemove() {
  const key = chosenKey();
  setText(page["confirm-text"], `Remove the secret for ${key.name}? Runs that use it will fail `
                                + "until a new one is saved. This cannot be undone.");
  setText(page["confirm-yes"], `Remove ${key.name}'s secret`);
  page["confirm-remove"].hidden = false;
  page["confirm-no"].focus();
}

async function remove() {
  const key = chosenKey();
  page["confirm-remove"].hidden = true;
  if (key && await change("api/keys/remove", { name: key.name })) await load();
}


// =============================================================================
// Loading
// =============================================================================

// Deleting a key removes its secret from the vault (first, while the key still exists), then
// its file, or its entry in keys.yml. A key type goes with its file. Templates or keys that
// still use either stop the review until they are changed.
async function openRemoval() {
  const kind = chosenType();
  const key  = kind ? null : chosenKey();
  page["secret-form"].hidden = page["confirm-remove"].hidden = page["type-detail"].hidden = true;
  page["edit-key"].hidden = page["edit-type"].hidden = page["delete-key"].hidden = true;
  for (const id of ["key-about", "key-state"]) page[id].hidden = true;
  page["key-form"].hidden = false;
  const back = () => drawKey();
  const done = async () => {
    history.replaceState(history.state, "", location.pathname + location.search);
    await load();
  };
  if (kind) {
    reviewRemoval(page["key-form"], organization, { what: `the key type ${kind.name}`, file: kind.file, back, done });
    return;
  }
  const inKeysFile = /\/keys\.ya?ml$/.test(key.file);
  const file = inKeysFile ? await readFile(organization, key.file) : null;
  reviewRemoval(page["key-form"], organization, {
    what: `the key ${key.name}`, back, done,
    ...(inKeysFile ? { wanted: [[key.file, spliceEntry(file?.text ?? "", key.line, key.name, null)]] } : { file: key.file }),
    note: key.set ? "Its secret is removed from the vault first, for good. " : "",
    before: async () => {
      if (!key.set) return "";
      const result = await send("api/keys/remove", { org: organization, name: key.name });
      return result.ok ? "" : (result.body.error ?? "Its secret could not be removed, so the key was kept.");
    },
  });
}

function openForm(key, options = {}) {
  page["secret-form"].hidden = true;
  page["confirm-remove"].hidden = true;
  page["edit-key"].hidden = true;
  for (const id of ["key-about", "key-state"]) page[id].hidden = true;
  if (!key) {
    setText(page["key-name"], "New key");
    setText(page["key-kind"], "");
  }
  page["key-form"].hidden = false;
  openKeyForm(page["key-form"], organization, key, view, async (saved, name) => {
    if (saved && !key && name) history.replaceState(history.state, "", `#${encodeURIComponent(name)}`);
    await load();
  }, options);
}

function openTypeForm(kind) {
  page["type-detail"].hidden = true;
  page["secret-form"].hidden = true;
  page["edit-type"].hidden = true;
  page["edit-key"].hidden = true;
  if (!kind) {
    setText(page["key-name"], "New key type");
    setText(page["key-kind"], "");
  }
  page["key-form"].hidden = false;
  openKeyTypeForm(page["key-form"], organization, kind, view.folder, async (saved, slug) => {
    if (saved && !kind && slug) history.replaceState(history.state, "", `#type:${encodeURIComponent(slug)}`);
    await load();
  });
}

async function load() {
  const response = await fetch(inOrganization("api/keys", organization));
  if (response.status === 401) goToLogin(`keys.html${location.search}`);
  if (!response.ok) throw new Error(String(response.status));
  drawKeys(await response.json());
}

async function start() {
  drawNavbar("keys");
  startPanels("keys");
  drawBackdrops();
  const { organizations } = await readOrganizations();
  organization = chosenOrganization(organizations);
  page["secret-form"].addEventListener("submit", save);
  page.remove.addEventListener("click", askToRemove);
  wireNewMenu(page["new-open"], page["new-menu"]);
  page["new-key"].addEventListener("click", () => openForm(null));
  page["new-type"].addEventListener("click", () => openTypeForm(null));
  page["edit-type"].addEventListener("click", () => openTypeForm(chosenType()));
  page["edit-key"].addEventListener("click", () => openForm(chosenKey()));
  page["delete-key"].addEventListener("click", () => openRemoval().catch(() => {}));
  page["confirm-yes"].addEventListener("click", remove);
  page["confirm-no"].addEventListener("click", () => { page["confirm-remove"].hidden = true; });
  addEventListener("hashchange", drawKey);
  await load();
}

start().catch((error) => setText(page["vault-status"], `Keys could not be read: ${error.message}`));
