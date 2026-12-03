// The Keys page: an organization's keys, whether each secret is set, and a write-only form for
// setting or removing one. Secrets typed here go to the server once and are never shown again,
// stored nowhere in the browser, and cleared from the form as soon as they are sent.

// =============================================================================
// Imports
// =============================================================================

import { drawBackdrops }                                     from "./backdrop.js";
import { element, setText }                                  from "./dom.js";
import { openKeyForm }                                       from "./keyform.js";
import { drawNavbar }                                        from "./navbar.js";
import { chosenOrganization, inOrganization, readOrganizations } from "./orgs.js";
import { goToLogin, send }                                   from "./session.js";
import { statusShape }                                       from "./shapes.js";
import { startPanels }                                       from "./panels.js";


// =============================================================================
// Constants
// =============================================================================

const page = Object.fromEntries(
  ["vault-status", "vault-closed", "keys", "key-name", "key-kind", "key-about", "key-state",
   "secret-form", "secret-fields", "form-problem", "save", "remove", "confirm-remove",
   "confirm-text", "confirm-yes", "confirm-no", "new-key", "edit-key", "key-form"].map((id) => [id, document.getElementById(id)]));

const KIND_NAMES = { ssh: "SSH key", password: "Username and password", become: "Become password",
                     vault: "Ansible Vault password", token: "API token" };

const FIELDS = {
  private_key: { label: "Private key", multiline: true,
                 help: "The whole key, from -----BEGIN to -----END." },
  passphrase : { label: "Passphrase", secret: true, help: "Only if the key has one." },
  username   : { label: "Username" },
  password   : { label: "Password", secret: true },
  token      : { label: "Token", secret: true },
};

let organization = "";
let keys         = [];
let view         = null;


// =============================================================================
// Helpers
// =============================================================================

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
  const when = new Date(key.set.at).toLocaleString();
  return `Secret stored (${key.set.fields.join(", ")}), set by ${key.set.by} on ${when}.${linked}`;
}

function showProblem(text) {
  page["form-problem"].hidden = !text;
  setText(page["form-problem"], text ?? "");
}


// =============================================================================
// Drawing
// =============================================================================

function keyRow(key) {
  const row  = element("a", "home-run file-row");
  row.href   = `#${encodeURIComponent(key.name)}`;
  row.dataset.name = key.name;
  const mark = key.stored_in !== "vault" ? "skipped" : key.set ? "ok" : "pending";
  const text = element("span", "home-run-text");
  text.append(element("span", "home-run-name", key.name),
              element("span", "small muted", KIND_NAMES[key.kind] ?? key.kind));
  const where = key.stored_in !== "vault" ? "on the server" : key.set ? "set" : "not set";
  row.append(statusShape(mark === "pending" ? null : mark), text, element("span", "small muted", where));
  return row;
}

function field(name, needed) {
  const about = FIELDS[name] ?? { label: name };
  const label = element("label", "form-field");
  const input = about.multiline ? element("textarea", "field") : element("input", "field");
  input.name = name;
  input.spellcheck = false;
  if (about.multiline) input.rows = 8;
  else                 input.type = about.secret ? "password" : "text";
  input.autocomplete = about.secret ? "new-password" : "off";
  input.required = needed;
  label.append(element("span", "name", `${about.label}${needed ? "" : " (optional)"}`), input);
  if (about.help) label.append(element("span", "help", about.help));
  return label;
}

function drawKey() {
  const key = chosenKey();
  for (const row of page.keys.querySelectorAll("[data-name]")) {
    row.setAttribute("aria-current", String(row.dataset.name === key?.name));
  }
  page["confirm-remove"].hidden = true;
  page["key-form"].hidden = true;
  page["key-form"].replaceChildren();
  for (const id of ["key-about", "key-state"]) page[id].hidden = false;
  page["edit-key"].hidden = !key?.can_edit;
  showProblem(null);
  if (!key) {
    setText(page["key-name"], keys.length ? "Choose a key" : "No keys yet");
    for (const id of ["key-kind", "key-about", "key-state"]) setText(page[id], "");
    page["secret-form"].hidden = true;
    return;
  }
  setText(page["key-name"], key.name);
  setText(page["key-kind"], KIND_NAMES[key.kind] ?? key.kind);
  setText(page["key-about"], key.description);
  setText(page["key-state"], setDescription(key));
  page["secret-form"].hidden = !key.can_change || !(key.needs.length + key.may_have.length);
  page["secret-fields"].replaceChildren(...key.needs.map((name) => field(name, true)),
                                        ...key.may_have.map((name) => field(name, false)));
  page.save.textContent = key.set ? "Replace secret" : "Save secret";
  page.remove.hidden    = !key.set;
}

function drawKeys(reply) {
  const { vault } = reply;
  view = reply;
  keys = reply.keys;
  page["new-key"].hidden = !reply.can_create;
  setText(page["vault-status"], vault.open ? `Vault open, master key from ${vault.source}.`
                                           : "Vault closed: no master key.");
  page["vault-closed"].hidden = vault.open;
  page.keys.replaceChildren(...(keys.length ? keys.map(keyRow)
    : [element("p", "empty", "No keys yet. Make one with New key, or list them in the organization's keys.yml.")]));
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
    showProblem(result.body.error ?? `The server said ${result.status}.`);
    return false;
  }
  return true;
}

async function save(event) {
  event.preventDefault();
  const key    = chosenKey();
  const values = valuesOf(page["secret-form"]);
  clear(page["secret-form"]);
  if (key && await change("api/keys/set", { name: key.name, values })) await load();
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

function openForm(key) {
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
  page["new-key"].addEventListener("click", () => openForm(null));
  page["edit-key"].addEventListener("click", () => openForm(chosenKey()));
  page["confirm-yes"].addEventListener("click", remove);
  page["confirm-no"].addEventListener("click", () => { page["confirm-remove"].hidden = true; });
  addEventListener("hashchange", drawKey);
  await load();
}

start().catch((error) => setText(page["vault-status"], `Keys could not be read: ${error.message}`));
