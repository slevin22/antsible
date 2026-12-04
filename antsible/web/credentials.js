// The Credentials page: an organization's credentials and credential types, a table each under
// its own tab (there may be many of either), and a pop-up over the table for one of them: whether
// its secret is set, changing it, and a write-only form for setting or removing the secret. Secrets typed here go to the server once and are never shown again,
// stored nowhere in the browser, and cleared from the form as soon as they are sent.

// =============================================================================
// Imports
// =============================================================================

import { drawBackdrops }                                     from "./backdrop.js";
import { element, linkTo, setText, pageParts, say, sayProblem } from "./dom.js";
import { dataTable }                                         from "./datatable.js";
import { popup }                                             from "./popup.js";
import { openCredentialTypeForm }                                   from "./credentialtypeform.js";
import { pickLink }                                          from "./linkpicker.js";
import { readFile }                                          from "./filereview.js";
import { openCredentialForm, spliceEntry }                          from "./credentialform.js";
import { offersConnect, onePasswordCard, openConnectForm, showsCard } from "./onepassword.js";
import { fieldName }                                         from "./forms.js";
import { drawKnownHosts }                                    from "./knownhosts.js";
import { drawNavbar }                                        from "./navbar.js";
import { wireNewMenu }                                       from "./newmenu.js";
import { chosenOrganization, inOrganization, readOrganizations } from "./orgs.js";
import { bulkOutcome, removeMany, reviewRemoval }            from "./removal.js";
import { cloneMany }                                         from "./clone.js";
import { confirmAction }                                     from "./confirm.js";
import { plural }                                            from "./format.js";
import { goToLogin, send }                                   from "./session.js";
import { statusShape }                                       from "./shapes.js";
import { startPanels }                                       from "./panels.js";
import { dateText, timeNode }                                from "./format.js";


// =============================================================================
// Constants
// =============================================================================

const page = pageParts(["onepassword", "vault-status", "vault-closed", "credentials", "credential-name", "credential-kind", "credential-about", "credential-state",
   "secret-form", "secret-fields", "form-problem", "save", "remove", "confirm-remove",
   "confirm-text", "confirm-yes", "confirm-no", "new-open", "new-menu", "new-credential", "new-onepassword", "edit-credential", "credential-form", "types", "new-type", "edit-type", "type-detail", "delete-credential",
   "tab-credentials", "tab-types"]);
// Which of the two tables was last shown, kept for this browser.
const TAB_STORAGE = "antsible-credentials-tab";

let organization = "";
let credentials  = [];
let view         = null;
// The two tables, and the pop-up one credential or type is shown and changed in.
let credentialTable = null;
let typeTable       = null;
let box             = null;
// A form for something new is open in the pop-up: nothing is chosen, yet it stays open.
let making          = false;


// =============================================================================
// Helpers
// =============================================================================

function chosenType() {
  const wanted = decodeURIComponent(location.hash.slice(1));
  return wanted.startsWith("type:") && view?.kinds[wanted.slice(5)] ? { slug: wanted.slice(5), ...view.kinds[wanted.slice(5)] } : null;
}

function chosenCredential() {
  const name = decodeURIComponent(location.hash.slice(1));
  return credentials.find((credential) => credential.name === name) ?? null;
}

function linkedText(credential) {
  const links = Object.entries(credential.linked ?? {});
  if (!links.length) return "";
  return ` ${links.map(([own, from]) => `Its ${own} is always the one in ${from}`).join("; ")}.`;
}

function setDescription(credential) {
  const linked = linkedText(credential);
  if (switchedOff(credential)) return `Its secret is kept in 1Password, at ${credential.stored_in}. 1Password is switched off on this server, so runs that need it stop until it is switched on again.${linked}`;
  if (credential.stored_in.startsWith("op://")) return `Its secret is kept in 1Password, at ${credential.stored_in}, and read once per run.${linked}`;
  if (credential.stored_in !== "vault") return `Its secret is kept on the server, in ${credential.stored_in}.${linked}`;
  if (!credential.set) return (credential.needs.length ? "No secret is stored yet." : "Nothing to store here.") + linked;
  const when = dateText(credential.set.at);
  return `Secret stored (${credential.set.fields.join(", ")}), set by ${credential.set.by} on ${when}.${linked}`;
}

function showProblem(text, body = null) {
  if (body?.help) sayProblem(page["form-problem"], body);
  else say(page["form-problem"], text);
}


// =============================================================================
// Drawing
// =============================================================================

// Where a credential's secret is kept, and whether it is there, in a word each.
const keptIn = (credential) => (credential.stored_in === "vault" ? "Antsible's vault"
  : credential.stored_in.startsWith("op://") ? "1Password" : "The server");
// A secret kept in 1Password while the server has 1Password switched off is not read.
const switchedOff = (credential) => credential.stored_in.startsWith("op://") && view?.onepassword?.offered === false;
const stateOf = (credential) => (switchedOff(credential) ? "1Password switched off"
  : credential.stored_in !== "vault" ? "Kept elsewhere" : credential.set ? "Set"
  : credential.needs.length ? "Not set" : "Nothing to set");

// The state cell: a switched-off 1Password links server administrators to where it is switched.
function stateRender(item) {
  if (switchedOff(item)) {
    return stateCell("ignored", view.server_admin
      ? linkTo("1Password switched off", "settings.html#integrations", "Open Server settings, Secret integrations, where 1Password is switched on or off")
      : "1Password switched off");
  }
  // Kept elsewhere is a fact, not a warning: an open circle, not the skipped triangle.
  return stateCell(item.stored_in !== "vault" ? "ignored" : item.set ? "ok" : null, stateOf(item));
}

// A state as its mark and its word together.
function stateCell(mark, word) {
  const cell = element("span", "with-mark");
  cell.append(statusShape(mark), word);
  return cell;
}

function credentialColumns() {
  return [
    { key: "name", label: "Name", value: (item) => item.name, fixed: true, className: "mono" },
    { key: "type", label: "Type", value: (item) => kindName(item.kind) },
    { key: "kept", label: "Kept in", value: keptIn },
    { key: "state", label: "State", value: stateOf,
      render: stateRender },
    { key: "by", label: "Set by", value: (item) => item.set?.by ?? "" },
    { key: "at", label: "Set on", value: (item) => item.set?.at ?? "", render: (item) => (item.set ? timeNode(item.set.at) : "") },
    { key: "fields", label: "Fields set", value: (item) => item.set?.fields ?? [], shown: false, className: "small mono" },
    { key: "linked", label: "Linked from", value: (item) => Object.values(item.linked ?? {}), shown: false, className: "small mono" },
    { key: "about", label: "Description", value: (item) => item.description, className: "small muted" },
  ];
}

function typeColumns() {
  return [
    { key: "name", label: "Name", value: (item) => item.name, fixed: true },
    { key: "slug", label: "Written as", value: (item) => item.slug, className: "mono" },
    { key: "origin", label: "Defined", value: (item) => (item.builtin ? "Built in" : "In this organization") },
    { key: "fields", label: "Fields", value: (item) => (item.fields ?? []).map((spec) => spec.name), className: "small mono" },
    { key: "used", label: "Credentials", number: true, value: (item) => credentials.filter((credential) => credential.kind === item.slug).length },
    { key: "file", label: "File", value: (item) => item.file ?? "", shown: false, className: "small mono" },
  ];
}

// Show one of the two tables; ``keep`` remembers it for next time.
function showTab(types, keep = true) {
  page.credentials.hidden = types;
  page.types.hidden       = !types;
  page["tab-credentials"].setAttribute("aria-pressed", String(!types));
  page["tab-types"].setAttribute("aria-pressed", String(types));
  if (!keep) return;
  try {
    localStorage.setItem(TAB_STORAGE, types ? "types" : "credentials");
  } catch {
    // Not kept; the choice lasts for this visit.
  }
}

// Choosing a row puts it in the address, which opens it in the pop-up (drawCredential).
function choose(address) {
  if (location.hash === address) drawCredential();
  else location.hash = address;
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
  // The form is submitted, so the browser itself stops a needed field being sent empty.
  input.required = needed;
  label.append(fieldName(spec.label || spec.name, needed), input);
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

// A field and, for those who may change the credential, a way to link it to another credential's field.
function fieldRow(credential, spec, needed) {
  const row = element("div", "secret-field");
  row.append(field(spec, needed));
  if (credential.can_edit) row.append(linkButton(credential, spec.name, "Link…"));
  return row;
}

function linkButton(credential, name, text) {
  const button = element("button", "button link-button", text);
  button.type = "button";
  button.title = "Read this field from another credential instead";
  button.addEventListener("click", async () => {
    const others = credentials.filter((other) => other.name !== credential.name && !Object.keys(other.links ?? {}).length);
    const chosen = await pickLink(name, others, (other) => typeFields(other.kind), credential.links?.[name] ?? "");
    if (chosen !== null) openForm(credential, { link: [name, chosen] });
  });
  return button;
}

// Fields this credential links from other credentials, each with a way to change or undo the link.
function linkedRows(credential) {
  return Object.entries(credential.linked ?? {}).map(([own, from]) => {
    const row  = element("div", "secret-field linked-field");
    const spec = typeFields(credential.kind).find((item) => item.name === own) ?? { label: own };
    const text = element("div", "form-field");
    text.append(element("span", "name", spec.label || own), element("span", "small muted", `Always read from ${from}`));
    row.append(text);
    if (credential.can_edit) row.append(linkButton(credential, own, "Change link…"));
    return row;
  });
}

// Optional fields not shown yet, offered from the type's template.
function addFieldControl(credential, optional, holder) {
  const shown = new Set(credential.set?.fields ?? []);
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
    holder.insertBefore(fieldRow(credential, spec, false), line);
    pick.querySelector(`option[value="${CSS.escape(spec.name)}"]`).remove();
    if (!pick.options.length) line.remove();
  });
  return line;
}

function drawType(kind) {
  setText(page["credential-name"], kind.name);
  setText(page["credential-kind"], kind.builtin ? "Built-in credential type" : `Credential type · ${kind.file}`);
  page["edit-type"].hidden = page["delete-credential"].hidden = kind.builtin || !view.can_create;
  page["delete-credential"].title = `Delete the credential type ${kind.name}: shows what would be removed first`;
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
  const users = credentials.filter((credential) => credential.kind === kind.slug);
  if (users.length) {
    const chips = element("div", "chips");
    chips.append(...users.map((credential) => { const link = element("a", "chip", credential.name); link.href = `#${encodeURIComponent(credential.name)}`; return link; }));
    parts.push(element("h3", "section-title", "Credentials of this type"), chips);
  }
  page["type-detail"].replaceChildren(...parts);
  page["type-detail"].hidden = false;
}

function drawCredential() {
  page["type-detail"].hidden = true;
  page["edit-type"].hidden = true;
  const kind = chosenType();
  if (kind) {
    making = false;
    showTab(true, false);
    box.open();
    page["credential-form"].hidden = true;
    page["credential-form"].replaceChildren();
    page["secret-form"].hidden = true;
    page["confirm-remove"].hidden = true;
    page["edit-credential"].hidden = true;
    for (const id of ["credential-about", "credential-state"]) setText(page[id], "");
    drawType(kind);
    return;
  }
  const credential = chosenCredential();
  page["confirm-remove"].hidden = true;
  page["credential-form"].hidden = true;
  page["credential-form"].replaceChildren();
  for (const id of ["credential-about", "credential-state"]) page[id].hidden = false;
  page["edit-credential"].hidden = page["delete-credential"].hidden = !credential?.can_edit;
  if (credential) page["delete-credential"].title = `Delete the credential ${credential.name}, with its secret: shows what would be removed first`;
  showProblem(null);
  if (!credential) {
    // Nothing chosen: the pop-up has nothing to show, and closes.
    for (const id of ["credential-kind", "credential-about", "credential-state"]) setText(page[id], "");
    page["secret-form"].hidden = true;
    making = false;
    box.close();
    return;
  }
  making = false;
  showTab(false, false);
  box.open();
  setText(page["credential-name"], credential.name);
  setText(page["credential-kind"], kindName(credential.kind));
  setText(page["credential-about"], credential.description);
  setText(page["credential-state"], setDescription(credential));
  page["secret-form"].hidden = !credential.can_change || !(credential.needs.length + credential.may_have.length);
  const specs    = typeFields(credential.kind);
  const specOf   = (name) => specs.find((item) => item.name === name) ?? { name, label: name, secret: true };
  const optional = credential.may_have.map(specOf);
  const shown    = new Set(credential.set?.fields ?? []);
  const holder   = page["secret-fields"];
  holder.replaceChildren(...credential.needs.map((name) => fieldRow(credential, specOf(name), true)),
                         ...optional.filter((spec) => shown.has(spec.name)).map((spec) => fieldRow(credential, spec, false)),
                         ...linkedRows(credential));
  const adder = addFieldControl(credential, optional, holder);
  if (adder) holder.append(adder);
  page.save.textContent = credential.set ? "Replace secret" : "Save secret";
  page.remove.hidden    = !credential.set;
}

function drawCredentials(reply) {
  const { vault } = reply;
  view = reply;
  credentials = reply.credentials;
  page["new-credential"].hidden = !reply.can_create;
  page["new-type"].hidden = !reply.can_create;
  typeTable.draw(Object.entries(reply.kinds).map(([slug, kind]) => ({ slug, ...kind })));
  setText(page["vault-status"], vault.open ? `Vault open, master key from ${vault.source}.`
                                           : "Vault closed: no master key.");
  page["vault-closed"].hidden = vault.open;
  page.onepassword.replaceChildren(...(showsCard(reply.onepassword) ? [onePasswordCard(reply, organization, openConnect)] : []));
  page["new-onepassword"].hidden = !(reply.can_create && offersConnect(reply.onepassword));
  credentialTable.draw(credentials);
  drawCredential();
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
    setTimeout(() => goToLogin(), 1500);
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
  const credential    = chosenCredential();
  const values = valuesOf(page["secret-form"]);
  clear(page["secret-form"]);
  const saved = credential ? await change("api/credentials/set", { name: credential.name, values }) : false;
  if (saved) {
    await load();
    // A secret that is part of a host name is saved, with a word that it is easy to guess.
    if (saved.warning) showProblem(saved.warning);
  }
}

function askToRemove() {
  const credential = chosenCredential();
  setText(page["confirm-text"], `Remove the secret for ${credential.name}? Runs that use it will fail `
                                + "until a new one is saved. This cannot be undone.");
  setText(page["confirm-yes"], `Remove ${credential.name}'s secret`);
  page["confirm-remove"].hidden = false;
  page["confirm-no"].focus();
}

async function remove() {
  const credential = chosenCredential();
  page["confirm-remove"].hidden = true;
  if (credential && await change("api/credentials/remove", { name: credential.name })) await load();
}


// =============================================================================
// Loading
// =============================================================================

// Deleting a credential removes its secret from the vault (first, while the credential still exists), then
// its file, or its entry in credentials.yml. A credential type goes with its file. Templates or credentials that
// still use either stop the review until they are changed.
async function openRemoval() {
  const kind = chosenType();
  const credential  = kind ? null : chosenCredential();
  page["secret-form"].hidden = page["confirm-remove"].hidden = page["type-detail"].hidden = true;
  page["edit-credential"].hidden = page["edit-type"].hidden = page["delete-credential"].hidden = true;
  for (const id of ["credential-about", "credential-state"]) page[id].hidden = true;
  page["credential-form"].hidden = false;
  const back = () => drawCredential();
  const done = async () => {
    history.replaceState(history.state, "", location.pathname + location.search);
    await load();
  };
  if (kind) {
    reviewRemoval(page["credential-form"], organization, { what: `the credential type ${kind.name}`, file: kind.file, back, done });
    return;
  }
  const inCredentialsFile = /\/credentials\.ya?ml$/.test(credential.file);
  const file = inCredentialsFile ? await readFile(organization, credential.file) : null;
  reviewRemoval(page["credential-form"], organization, {
    what: `the credential ${credential.name}`, name: credential.name, back, done,
    ...(inCredentialsFile ? { wanted: [[credential.file, spliceEntry(file?.text ?? "", credential.line, credential.name, null)]] } : { file: credential.file }),
    note: credential.set ? "Its secret is removed from the vault first, for good. " : "",
    before: async () => {
      if (!credential.set) return "";
      const result = await send("api/credentials/remove", { org: organization, name: credential.name });
      return result.ok ? "" : (result.body.error ?? "Its secret could not be removed, so the credential was kept.");
    },
  });
}

function openForm(credential, options = {}) {
  page["secret-form"].hidden = true;
  page["confirm-remove"].hidden = true;
  page["edit-credential"].hidden = true;
  for (const id of ["credential-about", "credential-state"]) page[id].hidden = true;
  if (!credential) {
    setText(page["credential-name"], "New credential");
    setText(page["credential-kind"], "");
    // Nothing to delete or edit yet.
    for (const id of ["delete-credential", "edit-type", "type-detail"]) page[id].hidden = true;
  }
  page["credential-form"].hidden = false;
  making = true;
  box.open();
  openCredentialForm(page["credential-form"], organization, credential, view, async (saved, name) => {
    if (saved && !credential && name) history.replaceState(history.state, "", `#${encodeURIComponent(name)}`);
    await load();
  }, options);
}

// Connecting 1Password, in the detail panel like a credential's form.
function openConnect() {
  page["secret-form"].hidden = true;
  page["confirm-remove"].hidden = true;
  for (const id of ["edit-credential", "edit-type", "delete-credential", "type-detail", "credential-about", "credential-state"]) page[id].hidden = true;
  setText(page["credential-name"], "1Password");
  setText(page["credential-kind"], "");
  page["credential-form"].hidden = false;
  making = true;
  box.open();
  openConnectForm(page["credential-form"], organization, view, async () => {
    page["credential-form"].hidden = true;
    await load();
  });
}

function openTypeForm(kind) {
  page["type-detail"].hidden = true;
  page["secret-form"].hidden = true;
  page["edit-type"].hidden = true;
  page["edit-credential"].hidden = true;
  if (!kind) {
    setText(page["credential-name"], "New credential type");
    setText(page["credential-kind"], "");
    for (const id of ["delete-credential", "credential-about", "credential-state"]) page[id].hidden = true;
  }
  page["credential-form"].hidden = false;
  making = true;
  box.open();
  openCredentialTypeForm(page["credential-form"], organization, kind, view.folder, async (saved, slug) => {
    if (saved && !kind && slug) history.replaceState(history.state, "", `#type:${encodeURIComponent(slug)}`);
    await load();
  });
}

// The bulk actions of the two tables, from their ticked rows. The status line is the vault's.
function nameList(names) {
  const list = element("ul", "small removal-list");
  list.append(...names.slice(0, 20).map((name) => element("li", "mono", name)));
  if (names.length > 20) list.append(element("li", "muted", `and ${names.length - 20} more`));
  return list;
}

const report = (text) => setText(page["vault-status"], text);
// A file's name without its folder and ending: the name a copy is opened by.
const stem = (path) => path.split("/").pop().replace(/\.ya?ml$/, "");

async function cloneCredentials(rows, skipped) {
  const result = await cloneMany(organization, { items: rows.map((item) => ({ name: item.name, file: item.file, line: item.line, credential: true })),
    noun: "credential", nouns: "credentials",
    note: `${rows.length === 1 ? "Its secret is" : "Their secrets are"} not copied: set each copy's secret.` });
  if (!result.made.length && !result.refused) return false;
  await load();
  report(bulkOutcome(result.made.length ? `Copied ${plural(result.made.length, "credential")}. Set ${result.made.length === 1 ? "its" : "each copy's"} secret.` : result.refused,
                     "credential", [[skipped, "not yours to copy"]]));
  if (result.made.length === 1) choose(`#${encodeURIComponent(result.made[0].copy)}`);
  return result.made.length > 0;
}

async function deleteCredentials(rows, skipped) {
  // Entries sharing a credentials.yml go highest line first, so each removal leaves the lines of the rest where they were.
  const ordered = [...rows].sort((a, b) => (b.line ?? 0) - (a.line ?? 0));
  const items = ordered.map((item) => (/\/credentials\.ya?ml$/.test(item.file)
    ? { name: item.name, wanted: [[item.file, (text) => spliceEntry(text, item.line, item.name, null)]] }
    : { name: item.name, file: item.file }));
  const withSecrets = ordered.filter((item) => item.set);
  const result = await removeMany(organization, { items, noun: "credential", nouns: "credentials",
    note: withSecrets.length ? `Stored secrets (${withSecrets.length}) are removed from the vault first, for good. ` : "",
    before: async () => {
      for (const item of withSecrets) {
        const reply = await send("api/credentials/remove", { org: organization, name: item.name });
        if (!reply.ok) return `${item.name}: ${reply.body.error ?? "its secret could not be removed, so nothing was deleted."}`;
      }
      return "";
    } });
  if (!result.deleted && !result.refused) return false;
  history.replaceState(history.state, "", location.pathname + location.search);
  await load();
  report(bulkOutcome(result.deleted ? `Deleted ${plural(result.deleted, "credential")}.` : result.refused, "credential",
                     [[skipped, "not yours to delete"]]));
  return result.deleted > 0;
}

async function cloneTypes(rows, skipped) {
  const result = await cloneMany(organization, { items: rows.map((item) => ({ name: item.name, file: item.file })),
    noun: "credential type", nouns: "credential types" });
  if (!result.made.length && !result.refused) return false;
  await load();
  report(bulkOutcome(result.made.length ? `Copied ${plural(result.made.length, "credential type")}.` : result.refused,
                     "credential type", [[skipped, "built in, or not yours to copy"]]));
  if (result.made.length === 1) choose(`#type:${encodeURIComponent(stem(result.made[0].file))}`);
  return result.made.length > 0;
}

async function deleteTypes(rows, skipped) {
  const result = await removeMany(organization, { items: rows.map((item) => ({ name: item.name, file: item.file })),
    noun: "credential type", nouns: "credential types" });
  if (!result.deleted && !result.refused) return false;
  history.replaceState(history.state, "", location.pathname + location.search);
  await load();
  report(bulkOutcome(result.deleted ? `Deleted ${plural(result.deleted, "credential type")}.` : result.refused, "credential type",
                     [[skipped, "built in, or not yours to delete"]]));
  return result.deleted > 0;
}

async function load() {
  const response = await fetch(inOrganization("api/credentials", organization));
  if (response.status === 401) goToLogin();
  if (!response.ok) throw new Error(String(response.status));
  drawCredentials(await response.json());
}

async function start() {
  drawNavbar("credentials");
  startPanels("credentials");
  drawBackdrops();
  const { organizations } = await readOrganizations();
  organization = chosenOrganization(organizations);
  // Closing the pop-up lets go of what it showed: the address names nothing again, and a form
  // left half filled in is dropped.
  box = popup(document.getElementById("credential-box"), { label: "Credential", closed: () => {
    making = false;
    page["credential-form"].hidden = true;
    page["credential-form"].replaceChildren();
    if (location.hash) history.replaceState(history.state, "", location.pathname + location.search);
  } });
  credentialTable = dataTable(page.credentials, null, {
    id: "credentials", columns: credentialColumns(), search: "Find credentials", sort: "name", noun: "credential",
    rowKey: (item) => item.name, pick: (item) => choose(`#${encodeURIComponent(item.name)}`),
    select: { actions: [
      { text: "Clone", title: "Copy the ticked credentials' settings; their secrets are not copied", allowed: (item) => Boolean(item.can_edit && item.file), run: cloneCredentials },
      { text: "Delete", title: "Delete the ticked credentials and their stored secrets; this cannot be undone", danger: true,
        allowed: (item) => Boolean(item.can_edit && item.file), run: deleteCredentials },
    ] },
    empty: "No credentials yet. A credential holds a secret runs use: a password, an SSH key, a token. Make one with New…, Credential.",
    howTo: "credentials/making-a-credential", noMatch: "No credential matches these filters.",
    filters: [
      { key: "type", label: "Type", options: (rows) => [...new Set(rows.map((item) => item.kind))].sort().map((kind) => [kind, kindName(kind)]),
        match: (item, value) => item.kind === value },
      { key: "kept", label: "Place", all: "Kept anywhere", options: (rows) => [...new Set(rows.map(keptIn))].sort().map((place) => [place, place]),
        match: (item, value) => keptIn(item) === value },
      { key: "state", label: "State", options: (rows) => [...new Set(rows.map(stateOf))].sort().map((state) => [state, state]),
        match: (item, value) => stateOf(item) === value },
    ],
  });
  typeTable = dataTable(page.types, null, {
    id: "credential-types", columns: typeColumns(), search: "Find credential types", sort: "name", noun: "credential type",
    rowKey: (item) => item.slug, pick: (item) => choose(`#type:${encodeURIComponent(item.slug)}`),
    select: { actions: [
      { text: "Clone", title: "Copy the ticked credential types under new names", allowed: (item) => Boolean(view?.can_create && !item.builtin && item.file), run: cloneTypes },
      { text: "Delete", title: "Delete the ticked credential types' files; one a credential uses stops it", danger: true,
        allowed: (item) => Boolean(view?.can_create && !item.builtin && item.file), run: deleteTypes },
    ] },
    empty: "No credential types.", noMatch: "No credential type matches these filters.",
    filters: [{ key: "origin", label: "Origin", all: "Built in and our own",
                options: () => [["builtin", "Built in"], ["own", "In this organization"]],
                match: (item, value) => (value === "builtin") === Boolean(item.builtin) }],
  });
  page["tab-credentials"].addEventListener("click", () => showTab(false));
  page["tab-types"].addEventListener("click", () => showTab(true));
  let kept = "";
  try {
    kept = localStorage.getItem(TAB_STORAGE) ?? "";
  } catch {
    // The Credentials table first, then.
  }
  showTab(kept === "types" || location.hash.startsWith("#type:"), false);
  page["secret-form"].addEventListener("submit", save);
  page.remove.addEventListener("click", askToRemove);
  wireNewMenu(page["new-open"], page["new-menu"]);
  // The SSH host keys runs have met, with Forget for one that changed for a good reason.
  const knownHosts = document.getElementById("known-hosts-part");
  drawKnownHosts(knownHosts, organization).catch(() => {});
  addEventListener("hashchange", () => {
    if (location.hash.startsWith("#known-hosts")) drawKnownHosts(knownHosts, organization).catch(() => {});
  });
  page["new-credential"].addEventListener("click", () => openForm(null));
  page["new-type"].addEventListener("click", () => openTypeForm(null));
  page["new-onepassword"].addEventListener("click", openConnect);
  page["edit-type"].addEventListener("click", () => openTypeForm(chosenType()));
  page["edit-credential"].addEventListener("click", () => openForm(chosenCredential()));
  page["delete-credential"].addEventListener("click", () => openRemoval().catch(() => {}));
  page["confirm-yes"].addEventListener("click", remove);
  page["confirm-no"].addEventListener("click", () => { page["confirm-remove"].hidden = true; });
  addEventListener("hashchange", drawCredential);
  await load();
}

start().catch((error) => setText(page["vault-status"], `Credentials could not be read: ${error.message}`));
