// Local accounts on People's Accounts tab, for instance administrators: a table of accounts
// with their email and state, each changed in its row, a last row to add one, and for each a
// temporary password (shown once, to pass on; it must be changed at the next sign-in) or an
// emailed link to choose one.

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

  // One row per account; Edit turns a row's cells into fields, and the last row adds one.
  const table = element("table", "account-table");
  const head  = element("tr");
  head.append(...["Username", "Name", "Email", "State", ""].map((title) => element("th", "", title)));
  const thead = element("thead");
  thead.append(head);
  const body = element("tbody");
  table.append(thead, body);

  function stateOf(account) {
    return [account.disabled ? "Switched off" : "", account.must_change ? "Must choose a new password" : "",
            account.has_password ? "" : "No password yet"].filter(Boolean).join(" · ") || "Can sign in";
  }

  function cell(...nodes) {
    const node = element("td");
    node.append(...nodes);
    return node;
  }

  async function saveAccount(fields) {
    const result = await send("api/accounts/save", fields);
    if (result.ok) drawAccounts(holder);
    else setText(said, result.body.error);
  }

  function shownRow(account) {
    const row = element("tr");
    row.dataset.username = account.username;
    const edit = rowButton("Edit", `Change ${account.username}'s name, email or whether they may sign in`);
    const temporary = rowButton("Temporary password", `Give ${account.username} a one-time password to sign in with`);
    const link = rowButton("Email a link", !view.email ? "Set up email first" : !account.email ? "This account has no email address"
      : `Email ${account.username} a link to choose a new password`);
    link.disabled = !view.email || !account.email;
    const remove = rowButton("Delete…", `Delete ${account.username}'s account`);
    // The password actions, used now and then, wait under ⋯.
    const more = rowButton("⋯", `Password actions for ${account.username}`);
    more.setAttribute("aria-label", more.title);
    more.setAttribute("aria-expanded", "false");
    const menu = element("div", "account-menu");
    menu.hidden = true;
    menu.append(temporary, link);
    const show = (open) => {
      menu.hidden = !open;
      more.setAttribute("aria-expanded", String(open));
    };
    more.addEventListener("click", (event) => {
      event.stopPropagation();
      show(menu.hidden);
    });
    menu.addEventListener("click", () => show(false));
    document.addEventListener("click", (event) => { if (!menu.contains(event.target) && event.target !== more) show(false); });
    document.addEventListener("keydown", (event) => { if (event.key === "Escape") show(false); });
    const actions = element("div", "account-actions");
    actions.append(edit, remove, more, menu);
    const state = element("span", `small${account.disabled || account.must_change || !account.has_password ? " account-flag" : " muted"}`, stateOf(account));
    row.append(cell(element("span", "mono", account.username)), cell(account.name || ""), cell(account.email || ""),
               cell(state), cell(actions));
    edit.addEventListener("click", () => row.replaceWith(editRow(account)));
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
      setText(state, "Must choose a new password");
      const shown = element("tr", "temporary-row");
      const note  = element("td");
      note.colSpan = 5;
      const box = element("div", "note temporary-password");
      box.append(element("p", "small", `Pass this to ${account.username} by a safe route. It is shown only now:`),
                 element("code", "mono", result.body.password));
      note.append(box);
      shown.append(note);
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
    return row;
  }

  // A row of fields: an account being changed, or (``account`` null) the new-account row.
  function editRow(account) {
    const row = element("tr", account ? "editing" : "adding");
    const username = input(account?.username, "sam", { label: "Username" });
    username.disabled = Boolean(account);
    const name  = input(account?.name, "Sam Levine", { label: "Name" });
    const email = input(account?.email, "sam@example.com", { label: "Email", type: "email" });
    const off = element("input");
    off.type = "checkbox";
    off.checked = Boolean(account?.disabled);
    const offLabel = element("label", "tick small");
    offLabel.append(off, element("span", "", "Switched off"));
    offLabel.title = "Cannot sign in while switched off";
    const save = button(account ? "Save" : "Add", true);
    save.title = account ? `Save ${account.username}` : "Make the account; then give it a temporary password or email a link";
    const actions = element("div", "account-actions");
    actions.append(save);
    if (account) {
      const cancel = button("Cancel");
      cancel.addEventListener("click", () => row.replaceWith(shownRow(account)));
      actions.append(cancel);
    }
    row.append(cell(username), cell(name), cell(email), cell(offLabel), cell(actions));
    const submit = () => saveAccount({ username: username.value.trim(), name: name.value.trim(), email: email.value.trim(), disabled: off.checked });
    save.addEventListener("click", submit);
    for (const field of [username, name, email]) {
      field.addEventListener("keydown", (event) => { if (event.key === "Enter") submit(); });
    }
    if (account) queueMicrotask(() => name.focus());
    return row;
  }

  body.append(...view.accounts.map(shownRow));
  if (view.enabled) body.append(editRow(null));
  else if (!view.accounts.length) {
    const empty = element("tr");
    const note  = element("td", "empty", "No local accounts.");
    note.colSpan = 5;
    empty.append(note);
    body.append(empty);
  }
  const scroll = element("div", "account-table-scroll");
  scroll.append(table);
  parts.push(element("h3", "section-title", "Local accounts"), scroll, said,
             ...signedIn(view, () => drawAccounts(holder), said));
  holder.replaceChildren(...parts);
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
