// The Credentials page: an organization's credentials, whether each secret is set, and a write-only form for
// setting or removing one. Secrets typed here go to the server once and are never shown again,
// stored nowhere in the browser, and cleared from the form as soon as they are sent.

// =============================================================================
// Imports
// =============================================================================

import { drawBackdrops }                                     from "./backdrop.js";
import { element, setText, pageParts, say, sayProblem, emptyState }                  from "./dom.js";
import { listRow, markCurrent }                              from "./listrow.js";
import { drawTree, treeOf }                                  from "./tree.js";
import { openCredentialTypeForm }                                   from "./credentialtypeform.js";
import { pickLink }                                          from "./linkpicker.js";
import { readFile }                                          from "./filereview.js";
import { openCredentialForm, spliceEntry }                          from "./credentialform.js";
import { onePasswordCard, openConnectForm }                  from "./onepassword.js";
import { fieldName }                                         from "./forms.js";
import { drawKnownHosts }                                    from "./knownhosts.js";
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

const page = pageParts(["onepassword", "vault-status", "vault-closed", "credentials", "credential-name", "credential-kind", "credential-about", "credential-state",
   "secret-form", "secret-fields", "form-problem", "save", "remove", "confirm-remove",
   "confirm-text", "confirm-yes", "confirm-no", "new-open", "new-menu", "new-credential", "edit-credential", "credential-form", "types", "new-type", "edit-type", "type-detail", "delete-credential"]);

let organization = "";
let credentials  = [];
let view         = null;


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

function credentialRow(credential) {
  const mark  = credential.stored_in !== "vault" ? "skipped" : credential.set ? "ok" : null;
  const where = credential.stored_in !== "vault" ? "on the server" : credential.set ? "set" : "not set";
  return listRow({ href: `#${encodeURIComponent(credential.name)}`, data: { name: credential.name }, name: credential.name,
                   detail: credential.description, end: where, mark: statusShape(mark),
                   title: credential.description || `${credential.name}: ${kindName(credential.kind)}, ${where}` });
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

function typeRow(slug, kind) {
  const used = credentials.filter((credential) => credential.kind === slug).length;
  return listRow({ href: `#type:${encodeURIComponent(slug)}`, data: { type: slug }, name: kind.name,
                   detail: `${kind.builtin ? "Built in" : slug} · ${plural(used, "credential")}`,
                   mark: statusShape(kind.builtin ? "skipped" : "ok"),
                   title: kind.builtin ? `${kind.name}, built in` : `${kind.name}, defined in this organization` });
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
  markCurrent(page.types, "type", location.hash.startsWith("#type:") ? decodeURIComponent(location.hash.slice(6)) : null);
  page["type-detail"].hidden = true;
  page["edit-type"].hidden = true;
  const kind = chosenType();
  if (kind) {
    markCurrent(page.credentials, "name", null);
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
  markCurrent(page.credentials, "name", credential?.name);
  page["confirm-remove"].hidden = true;
  page["credential-form"].hidden = true;
  page["credential-form"].replaceChildren();
  for (const id of ["credential-about", "credential-state"]) page[id].hidden = false;
  page["edit-credential"].hidden = page["delete-credential"].hidden = !credential?.can_edit;
  if (credential) page["delete-credential"].title = `Delete the credential ${credential.name}, with its secret: shows what would be removed first`;
  showProblem(null);
  if (!credential) {
    setText(page["credential-name"], credentials.length ? "Choose a credential" : "No credentials yet");
    for (const id of ["credential-kind", "credential-about", "credential-state"]) setText(page[id], "");
    page["secret-form"].hidden = true;
    return;
  }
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
  page.types.replaceChildren(...Object.entries(reply.kinds).map(([slug, kind]) => typeRow(slug, kind)));
  setText(page["vault-status"], vault.open ? `Vault open, master key from ${vault.source}.`
                                           : "Vault closed: no master key.");
  page["vault-closed"].hidden = vault.open;
  page.onepassword.replaceChildren(onePasswordCard(reply, organization, openConnect));
  // Credentials by their type, as folders that fold.
  page.credentials.replaceChildren(...(credentials.length
    ? drawTree(treeOf(credentials, (credential) => [kindName(credential.kind)]), credentialRow, { storage: "antsible-credentials-closed" })
    : [emptyState("No credentials yet. Make one with New…, Credential. Or list them in the organization's credentials.yml.", "credentials/making-a-credential")]));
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
    what: `the credential ${credential.name}`, back, done,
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
  }
  page["credential-form"].hidden = false;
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
  }
  page["credential-form"].hidden = false;
  openCredentialTypeForm(page["credential-form"], organization, kind, view.folder, async (saved, slug) => {
    if (saved && !kind && slug) history.replaceState(history.state, "", `#type:${encodeURIComponent(slug)}`);
    await load();
  });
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
  page["edit-type"].addEventListener("click", () => openTypeForm(chosenType()));
  page["edit-credential"].addEventListener("click", () => openForm(chosenCredential()));
  page["delete-credential"].addEventListener("click", () => openRemoval().catch(() => {}));
  page["confirm-yes"].addEventListener("click", remove);
  page["confirm-no"].addEventListener("click", () => { page["confirm-remove"].hidden = true; });
  addEventListener("hashchange", drawCredential);
  await load();
}

start().catch((error) => setText(page["vault-status"], `Credentials could not be read: ${error.message}`));
