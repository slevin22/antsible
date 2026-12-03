// Local accounts in Settings, for instance administrators: each account with its email and
// state, a form to make or change one, and for each a temporary password (shown once, to pass
// on; it must be changed at the next sign-in) or an emailed link to choose one.

// =============================================================================
// Imports
// =============================================================================

import { confirmAction }    from "./confirm.js";
import { element, setText } from "./dom.js";
import { send }             from "./session.js";


// =============================================================================
// Helpers
// =============================================================================

function labelled(text, control, help = "") {
  const label = element("label", "form-field");
  label.append(element("span", "name", text), control, element("span", "help", help));
  return label;
}

function input(value, placeholder = "", type = "text") {
  const box = element("input", "field");
  box.type = type;
  box.value = value ?? "";
  box.placeholder = placeholder;
  box.spellcheck = false;
  return box;
}

function button(text, primary = false) {
  const node = element("button", primary ? "button-primary" : "button", text);
  node.type = "button";
  return node;
}


// =============================================================================
// Core logic
// =============================================================================

export async function drawAccounts(holder) {
  const response = await fetch("api/accounts");
  if (!response.ok) {
    holder.replaceChildren(element("p", "small muted", "Only instance administrators manage accounts."));
    return;
  }
  const view = await response.json();
  const said = element("p", "small");
  said.setAttribute("role", "status");
  const parts = [];
  if (!view.enabled) parts.push(element("p", "note small", "Local accounts are switched off. Switch them on under Sign-in methods, Local accounts."));
  if (!view.rules.allow.some((rule) => rule.startsWith("local:")) && !view.rules.admins.some((rule) => rule.startsWith("local:"))) {
    parts.push(element("p", "note small", "No access rule names a local account yet. Add local:* (or local:name) under Access, Who may view."));
  }

  const list = element("div", "account-list");
  for (const account of view.accounts) {
    const row  = element("div", "account-row");
    const text = element("div", "home-run-text");
    const state = [account.disabled ? "Switched off" : "", account.must_change ? "Must choose a new password" : "",
                   account.has_password ? "" : "No password yet"].filter(Boolean).join(" · ");
    text.append(element("span", "home-run-name mono", account.username),
                element("span", "small muted", [account.name, account.email].filter(Boolean).join(" · ") || "No name or email"),
                element("span", "small account-state", state));
    const actions = element("div", "form-actions");
    const edit = button("Edit");
    const temporary = button("Temporary password");
    const link = button("Email a link");
    link.disabled = !view.email || !account.email;
    link.title = !view.email ? "Set up email first" : !account.email ? "This account has no email address" : "";
    const remove = button("Delete…");
    actions.append(edit, temporary, link, remove);
    row.append(text, actions);
    list.append(row);
    edit.addEventListener("click", () => openForm(account));
    temporary.addEventListener("click", async () => {
      const yes = await confirmAction(`Give ${account.username} a temporary password?`,
        "Their current password stops working and they are signed out. They choose their own at the next sign-in.",
        "Make one", "Keep it");
      if (!yes) return;
      const result = await send("api/accounts/temporary", { username: account.username });
      if (!result.ok) {
        setText(said, result.body.error);
        return;
      }
      setText(text.querySelector(".account-state"), "Must choose a new password");
      const shown = element("div", "note temporary-password");
      const code = element("code", "mono", result.body.password);
      shown.append(element("p", "small", `Pass this to ${account.username} by a safe route. It is shown only now:`), code);
      row.after(shown);
    });
    link.addEventListener("click", async () => {
      const result = await send("api/accounts/email-reset", { username: account.username });
      setText(said, result.ok ? `${result.body.message} (${account.email})` : result.body.error);
    });
    remove.addEventListener("click", async () => {
      const yes = await confirmAction(`Delete ${account.username}?`, "They are signed out and can no longer sign in. This cannot be undone.",
                                      "Delete", "Keep it");
      if (!yes) return;
      const result = await send("api/accounts/delete", { username: account.username });
      if (result.ok) drawAccounts(holder);
      else setText(said, result.body.error);
    });
  }
  if (!view.accounts.length) list.append(element("p", "empty", "No local accounts yet."));
  const add = button("New account");
  const form = element("div", "account-form");
  form.hidden = true;
  add.addEventListener("click", () => openForm(null));
  parts.push(list, add, form, said);
  holder.replaceChildren(...parts);

  function openForm(account) {
    form.hidden = false;
    const username = input(account?.username, "sam");
    username.disabled = Boolean(account);
    const name = input(account?.name, "Sam Levine");
    const email = input(account?.email, "sam@example.com", "email");
    const off = element("input");
    off.type = "checkbox";
    off.checked = Boolean(account?.disabled);
    const offLabel = element("label", "tick");
    offLabel.append(off, element("span", "", "Switched off (cannot sign in)"));
    const save = button(account ? "Save" : "Make the account", true);
    const cancel = button("Cancel");
    const actions = element("div", "form-actions");
    actions.append(save, cancel);
    const grid = element("div", "builder-head");
    grid.append(labelled("Username", username, "Lowercase letters, digits, dots, dashes and _"),
                labelled("Name", name), labelled("Email", email, "For reset links"));
    form.replaceChildren(element("h3", "section-title", account ? `Change ${account.username}` : "New account"), grid, offLabel,
                         element("p", "small muted", account ? "" : "Then give it a temporary password, or email a link to choose one."), actions);
    username.focus();
    cancel.addEventListener("click", () => { form.hidden = true; });
    save.addEventListener("click", async () => {
      const result = await send("api/accounts/save", { username: username.value, name: name.value, email: email.value, disabled: off.checked });
      if (result.ok) drawAccounts(holder);
      else setText(said, result.body.error);
    });
  }
}

// A field and button that send a test email to an address.
export function emailTest() {
  const box = input("", "you@example.com", "email");
  box.setAttribute("aria-label", "Send a test to");
  const go = button("Send a test email");
  const said = element("p", "small");
  said.setAttribute("role", "status");
  go.addEventListener("click", async () => {
    setText(said, "Sending…");
    const result = await send("api/settings/test-email", { to: box.value.trim() });
    setText(said, result.ok ? result.body.message : result.body.error);
  });
  const line = element("div", "add-field");
  line.append(box, go);
  const holder = element("div", "email-test");
  holder.append(element("p", "small muted", "Save first; the test uses the saved settings."), line, said);
  return holder;
}
