// Local accounts in Settings, for instance administrators: each account with its email and
// state, a form to make or change one, and for each a temporary password (shown once, to pass
// on; it must be changed at the next sign-in) or an emailed link to choose one.

// =============================================================================
// Imports
// =============================================================================

import { actionRow, rowButton } from "./actionrow.js";
import { confirmAction }    from "./confirm.js";
import { element, setText } from "./dom.js";
import { input, labelled }  from "./forms.js";
import { plural }           from "./format.js";
import { send }             from "./session.js";


// =============================================================================
// Helpers
// =============================================================================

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

  const list = element("div", "action-list account-list");
  for (const account of view.accounts) {
    const state = [account.disabled ? "Switched off" : "", account.must_change ? "Must choose a new password" : "",
                   account.has_password ? "" : "No password yet"].filter(Boolean).join(" · ");
    const stateLine = element("span", "small account-state", state);
    const edit = rowButton("Edit", `Change ${account.username}'s name, email or whether they may sign in`);
    const temporary = rowButton("Temporary password", `Give ${account.username} a one-time password to sign in with`);
    const link = rowButton("Email a link", !view.email ? "Set up email first" : !account.email ? "This account has no email address"
      : `Email ${account.username} a link to choose a new password`);
    link.disabled = !view.email || !account.email;
    const remove = rowButton("Delete…", `Delete ${account.username}'s account`);
    const row = actionRow({ label: account.username, actions: [edit, temporary, link, remove], body: [
      element("span", "home-run-name mono", account.username),
      element("span", "small muted", [account.name, account.email].filter(Boolean).join(" · ") || "No name or email"),
      stateLine] });
    row.dataset.username = account.username;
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
      setText(stateLine, "Must choose a new password");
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
  if (!view.accounts.length) list.append(element("p", "empty", view.enabled ? "No local accounts yet." : "No local accounts."));
  const add = button("New account");
  const form = element("div", "account-form");
  form.hidden = true;
  add.addEventListener("click", () => openForm(null));
  add.hidden = !view.enabled;
  parts.push(element("h3", "section-title", "Local accounts"), list, add, form, said,
             ...signedIn(view, () => drawAccounts(holder), said));
  holder.replaceChildren(...parts);

  function openForm(account) {
    form.hidden = false;
    const username = input(account?.username, "sam");
    username.disabled = Boolean(account);
    const name = input(account?.name, "Sam Levine");
    const email = input(account?.email, "sam@example.com", { type: "email" });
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

// Who is signed in now, each person once, with a way to sign them out everywhere.
function signedIn(view, redraw, said) {
  const rows = (view.signed_in ?? []).map((person) => {
    const label = `${person.method}:${person.username}`;
    const out = rowButton("Sign out everywhere", `End every browser session ${label} has`);
    out.addEventListener("click", async () => {
      const yes = await confirmAction(`Sign ${label} out everywhere?`,
        "Every browser they are signed in with is signed out now. They can sign in again.", "Sign out", "Leave them");
      if (!yes) return;
      const result = await send("api/accounts/sign-out", { method: person.method, username: person.username });
      if (result.ok) redraw();
      else setText(said, result.body.error);
    });
    const minutes = Math.round(person.seconds / 60);
    const since = minutes < 1 ? "just now" : minutes < 90 ? `${minutes} minutes ago` : `${Math.round(minutes / 60)} hours ago`;
    const row = actionRow({ label, actions: [out], body: [element("span", "home-run-name mono", label),
      element("span", "small muted", `${plural(person.browsers, "browser")} · latest sign-in ${since}`)] });
    row.dataset.person = label;
    return row;
  });
  const list = element("div", "action-list");
  list.append(...(rows.length ? rows : [element("p", "empty", "Nobody is signed in.")]));
  return [element("h3", "section-title", "Signed in now"), list];
}

// A field and button that send a test email to an address.
export function emailTest() {
  const box = input("", "you@example.com", { type: "email" });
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
