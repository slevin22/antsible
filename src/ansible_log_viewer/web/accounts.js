// Local accounts on People's Accounts tab, for instance administrators: a table of accounts
// with their email and state, each changed in its row, a last row to add one, and for each a
// temporary password (shown once, to pass on; it must be changed at the next sign-in) or an
// emailed link to choose one.

// =============================================================================
// Imports
// =============================================================================

import { actionRow, rowButton } from "./actionrow.js";
import { confirmAction }    from "./confirm.js";
import { dataTable }        from "./datatable.js";
import { element, setText, sayProblem } from "./dom.js";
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

  // The accounts in the table engine; Edit opens a row's fields in its place, and a form under
  // the table adds one.
  function stateOf(account) {
    return [account.disabled ? "Switched off" : "", account.must_change ? "Must choose a new password" : "",
            account.has_password ? "" : "No password yet"].filter(Boolean).join(" · ") || "Can sign in";
  }

  async function saveAccount(fields) {
    const result = await send("api/accounts/save", fields);
    if (result.ok) drawAccounts(holder);
    else sayProblem(said, result.body);
  }

  function accountActions(account) {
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
    const buttons = element("span", "account-actions");
    buttons.append(edit, remove, more, menu);
    edit.addEventListener("click", () => {
      const row = edit.closest("tr");
      const line = element("tr", "editing");
      const cell = element("td");
      cell.colSpan = row.children.length;
      cell.append(accountFields(account));
      line.append(cell);
      row.replaceWith(line);
    });
    temporary.addEventListener("click", async () => {
      const yes = await confirmAction(`Give ${account.username} a temporary password?`,
        "Their current password stops working and they are signed out. They choose their own at the next sign-in.",
        "Make one", "Keep it");
      if (!yes) return;
      const result = await send("api/accounts/temporary", { username: account.username });
      if (!result.ok) {
        sayProblem(said, result.body);
        return;
      }
      const row = more.closest("tr");
      const shown = element("tr", "temporary-row");
      const note  = element("td");
      note.colSpan = row.children.length;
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
      else sayProblem(said, result.body);
    });
    return [buttons];
  }

  // An account's fields in a line: one being changed, or (``account`` null) a new one.
  function accountFields(account) {
    const line = element("div", "account-fields");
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
    line.append(username, name, email, offLabel, save);
    if (account) {
      const cancel = button("Cancel");
      cancel.addEventListener("click", () => drawAccounts(holder));
      line.append(cancel);
    }
    const submit = () => saveAccount({ username: username.value.trim(), name: name.value.trim(), email: email.value.trim(), disabled: off.checked });
    save.addEventListener("click", submit);
    for (const field of [username, name, email]) {
      field.addEventListener("keydown", (event) => { if (event.key === "Enter") submit(); });
    }
    if (account) queueMicrotask(() => name.focus());
    return line;
  }

  const tableHolder = element("div", "accounts-table");
  dataTable(tableHolder, view.accounts, {
    id: "accounts", search: "Find accounts", noun: "account", rowKey: (account) => account.username, sort: "username",
    columns: [
      { key: "username", label: "Username", fixed: true, value: (account) => account.username, className: "mono" },
      { key: "name", label: "Name", value: (account) => account.name || "" },
      { key: "email", label: "Email", value: (account) => account.email || "" },
      { key: "state", label: "State", value: stateOf,
        render: (account) => element("span", `small${account.disabled || account.must_change || !account.has_password ? " account-flag" : " muted"}`, stateOf(account)) },
    ],
    filters: [{ key: "state", label: "State", all: "Every state", options: () => [["on", "Can sign in"], ["off", "Switched off"],
                                                                                 ["change", "Must choose a new password"], ["none", "No password yet"]],
                match: (account, value) => ({ on: !account.disabled && !account.must_change && account.has_password, off: account.disabled,
                                              change: account.must_change, none: !account.has_password })[value] }],
    actions: accountActions,
    empty: view.enabled ? "No local accounts yet." : "No local accounts.", howTo: "accounts/local-accounts", noMatch: "No account matches.",
  });
  const adding = view.enabled ? [element("p", "small muted", "Add an account:"), accountFields(null)] : [];
  parts.push(element("h3", "section-title", "Local accounts"), tableHolder, ...adding, said,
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
      else sayProblem(said, result.body);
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
