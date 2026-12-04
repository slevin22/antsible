// 1Password on the Credentials page: whether the organization is connected, connecting it with
// a service account's token in one short form, and choosing a secret reference by vault, item
// and field instead of typing op://… by hand. Only names cross to the page; a field's value never
// leaves the server.

// =============================================================================
// Imports
// =============================================================================

import { element, helpLink, linkTo, say }          from "./dom.js";
import { readFile, reviewFiles }                    from "./filereview.js";
import { input, labelled }                          from "./forms.js";
import { plural }                                   from "./format.js";
import { send }                                     from "./session.js";


// =============================================================================
// Constants
// =============================================================================

// The credential Connect makes to hold the token, when the organization has none yet.
export const TOKEN_CREDENTIAL = "onepassword-token";

const SERVICE_ACCOUNTS = "https://developer.1password.com/docs/service-accounts/get-started/";
const INSTALL_OP       = "https://developer.1password.com/docs/cli/get-started/";
const BROWSE           = "api/credentials/onepassword";
// The token is set once the new credential has loaded, which takes the config a moment.
const SET_TRIES = 12;
const SET_WAIT  = 500;


// =============================================================================
// Helpers
// =============================================================================

function button(text, title, primary = false) {
  const node = element("button", primary ? "button-primary" : "button", text);
  node.type  = "button";
  node.title = title;
  return node;
}

const pause = (ms) => new Promise((done) => { setTimeout(done, ms); });

// A line of feedback, in the failed colour when it is a problem.
function tell(node, text, failed = false) {
  say(node, text);
  node.classList.toggle("failed", failed);
}

// What a token can see, said in a sentence.
function vaultsText(vaults) {
  if (!vaults.length) return "The token works, but it can read no vaults yet: give its service account access to the vaults with your secrets.";
  return `It can read ${plural(vaults.length, "vault")}: ${vaults.join(", ")}.`;
}

// A reference to a field: op://vault/item/field, or op://vault/item/section/field.
export function referenceOf(vault, item, field) {
  return `op://${[vault, item, field.section, field.label].filter(Boolean).join("/")}`;
}

// The token's credential, as an entry of credentials.yml.
const TOKEN_ENTRY = (name, indent) => [
  `${indent}# The 1Password service account's token; the token itself is in Antsible's vault.`,
  `${indent}${name}:`, `${indent}  kind: token`, `${indent}  description: 1Password service account`];

// credentials.yml with the organization's 1Password token named at its end, and (with
// ``addCredential``) the credential that holds it added to its credentials: first among them,
// or as a new credentials: mapping when the file has none.
export function withTokenNamed(text, name, addCredential = false) {
  let lines = (text ?? "").replace(/\s*$/, "").split("\n").filter((line, index, all) => all.length > 1 || line);
  if (addCredential) {
    const at = lines.findIndex((line) => /^credentials:\s*(\{\s*\})?\s*(#.*)?$/.test(line));
    if (at === -1) {
      lines = [...lines, ...(lines.length ? [""] : []), "credentials:", ...TOKEN_ENTRY(name, "  ")];
    } else {
      const next   = lines.slice(at + 1).find((line) => line.trim() && !line.trim().startsWith("#"));
      const indent = next?.match(/^(\s+)/)?.[1] ?? "  ";
      lines.splice(at, 1, "credentials:", ...TOKEN_ENTRY(name, indent));
    }
  }
  return `${[...lines, ...(lines.length ? [""] : []),
             "# The credential holding this organization's 1Password service-account token.",
             "onepassword:", `  token: ${name}`].join("\n")}\n`;
}


// =============================================================================
// Core logic
// =============================================================================

// Whether the Credentials page shows the 1Password card: only while the server offers 1Password
// and the organization uses it (a credential kept there, or its token credential named).
// Otherwise an organization that wants it connects from New.
export function showsCard(state) {
  return Boolean(state && state.offered !== false && state.used);
}

// Whether New offers Connect 1Password: offered by the server and not yet in use here.
export function offersConnect(state) {
  return Boolean(state && state.offered !== false && !state.used);
}

// The 1Password line under the vault's status, from the Credentials page's ``view``. ``connect()``
// opens the form to connect it (or change its token).
export function onePasswordCard(view, organization, connect) {
  const state = view.onepassword ?? {};
  const card  = element("div", "onepassword-card");
  const said  = element("p", "small");
  said.setAttribute("role", "status");
  const title = element("strong", "", "1Password");
  if (!state.installed) {
    said.append(title, ": its op command is not installed on this server, so secrets kept in 1Password cannot be read. ",
                linkTo("How to install it", INSTALL_OP, "1Password's guide to installing op, its command-line tool"), " ",
                helpLink("credentials/1password", "1Password, in the Guide"));
    card.append(said);
    return card;
  }
  if (!state.connected) {
    said.append(title, state.token ? `: the credential ${state.token} holds its token, but none is set yet.`
                                   : ": not connected. Connect it to keep secrets in 1Password.");
    card.append(said);
    if (view.can_create) {
      const start = button("Connect 1Password", "Paste a 1Password service account's token", true);
      start.addEventListener("click", connect);
      card.append(start);
    }
    return card;
  }
  said.append(title, `: connected, with the token in ${state.token}.`);
  const test   = button("Test", "Check the token still works, and see the vaults it reads");
  const change = button("Change token", "Paste a new service account token");
  const result = element("p", "small");
  result.setAttribute("role", "status");
  test.addEventListener("click", async () => {
    test.disabled = true;
    tell(result, "Asking 1Password…");
    const reply = await send(BROWSE, { org: organization });
    test.disabled = false;
    tell(result, reply.ok ? vaultsText(reply.body.vaults) : reply.body.error, !reply.ok);
  });
  change.addEventListener("click", connect);
  const actions = element("div", "form-actions");
  actions.append(test, ...(view.can_create ? [change] : []));
  card.append(said, actions, result);
  return card;
}

// The form that connects 1Password, in ``container``: paste the token, test it, then connect,
// which (when the organization has no token credential yet) reviews and saves the config that
// names one, and then keeps the token in the vault. ``done(connected)`` closes it.
export function openConnectForm(container, organization, view, done) {
  const holder = view.onepassword?.token ?? null;
  const name   = holder ?? TOKEN_CREDENTIAL;
  const form   = element("div", "builder");
  const token  = input("", "ops_…", { type: "password" });
  token.autocomplete = "off";
  const result = element("p", "small");
  result.setAttribute("role", "status");
  const test    = button("Test the token", "Ask 1Password which vaults this token can read");
  const connect = button(holder ? "Keep this token" : "Connect", "Test the token, then keep it in Antsible's vault", true);
  const cancel  = button("Cancel", "Leave without connecting");
  const intro   = element("p", "small");
  intro.append("Antsible reads secrets kept in 1Password with a service account: a token that reads only the vaults you give it. ",
               linkTo("Make one in 1Password", SERVICE_ACCOUNTS, "1Password's guide to service accounts"),
               ", give it read access to the vaults holding your secrets, and paste its token here. It is kept in Antsible's vault and never shown again.");
  const actions = element("div", "form-actions");
  actions.append(connect, test, cancel);
  form.append(element("h3", "section-title", holder ? "Change the 1Password token" : "Connect 1Password"), intro,
              labelled("Service account token", token, "Starts with ops_", { required: true }), actions, result);
  container.replaceChildren(form);
  queueMicrotask(() => token.focus());

  async function tried() {
    const typed = token.value.trim();
    if (!typed) {
      tell(result, "Paste the service account's token first.", true);
      token.focus();
      return null;
    }
    tell(result, "Asking 1Password…");
    const reply = await send(BROWSE, { org: organization, token: typed });
    tell(result, reply.ok ? vaultsText(reply.body.vaults) : reply.body.error, !reply.ok);
    return reply.ok ? typed : null;
  }

  // The token goes into the vault once its credential has loaded.
  async function keep(typed) {
    for (let tries = 0; tries < SET_TRIES; tries += 1) {
      const reply = await send("api/credentials/set", { org: organization, name, values: { token: typed } });
      if (reply.ok) return true;
      if (reply.status !== 404) {
        tell(result, reply.body.error ?? `The server said ${reply.status}.`, true);
        return false;
      }
      await pause(SET_WAIT);
    }
    tell(result, `The credential ${name} did not appear; try Connect again in a moment.`, true);
    return false;
  }

  test.addEventListener("click", tried);
  cancel.addEventListener("click", () => done(false));
  connect.addEventListener("click", async () => {
    connect.disabled = true;
    const typed = await tried();
    connect.disabled = false;
    if (!typed) return;
    if (holder) {
      if (await keep(typed)) done(true);
      return;
    }
    // No token credential named yet: credentials.yml gains one (unless a credential of that
    // name is already there) and names it as the organization's 1Password token.
    const listed = `${view.folder}/credentials.yml`;
    const current = await readFile(organization, listed);
    const exists  = view.credentials.some((credential) => credential.name === name);
    const shown = [...container.childNodes];
    await reviewFiles(container, organization, {
      wanted: [[listed, withTokenNamed(current?.text, name, !exists)]], focus: listed, saveText: "Save and connect",
      back: () => container.replaceChildren(...shown),
      done: async (saved) => {
        if (!saved) return;
        container.replaceChildren(...shown);
        if (await keep(typed)) done(true);
      },
    });
  });
}

// A picker for a secret reference: choose a vault, an item, then a field, and ``chosen(reference)``
// is told op://vault/item/field. Lists come from the organization's own token.
export function referencePicker(organization, chosen) {
  const holder = element("div", "op-picker");
  const said   = element("p", "small");
  said.setAttribute("role", "status");
  const vault  = element("select", "field");
  const item   = element("select", "field");
  const field  = element("select", "field");
  let fields   = [];
  const fill = (select, names, empty) => {
    select.replaceChildren(element("option", "", empty), ...names.map((name) => {
      const option = element("option", "", name);
      option.value = name;
      return option;
    }));
    select.firstChild.value = "";
  };
  const ask = async (body) => {
    tell(said, "Asking 1Password…");
    const reply = await send(BROWSE, { org: organization, ...body });
    tell(said, "");
    if (!reply.ok) tell(said, reply.body.error, true);
    return reply.ok ? reply.body : null;
  };
  vault.addEventListener("change", async () => {
    fill(item, [], "Choose the item");
    fill(field, [], "Choose the field");
    if (!vault.value) return;
    const found = await ask({ vault: vault.value });
    if (found) fill(item, found.items, found.items.length ? "Choose the item" : "No items in this vault");
  });
  item.addEventListener("change", async () => {
    fill(field, [], "Choose the field");
    if (!item.value) return;
    const found = await ask({ vault: vault.value, item: item.value });
    fields = found?.fields ?? [];
    fill(field, fields.map((entry) => (entry.section ? `${entry.section} / ${entry.label}` : entry.label)), "Choose the field");
  });
  field.addEventListener("change", () => {
    const picked = fields.find((entry) => (entry.section ? `${entry.section} / ${entry.label}` : entry.label) === field.value);
    if (picked) chosen(referenceOf(vault.value, item.value, picked));
  });
  fill(vault, [], "Choose the vault");
  fill(item, [], "Choose the item");
  fill(field, [], "Choose the field");
  holder.append(labelled("Vault", vault), labelled("Item", item), labelled("Field", field), said);
  ask({}).then((found) => { if (found) fill(vault, found.vaults, found.vaults.length ? "Choose the vault" : "The token reads no vaults"); });
  return holder;
}
