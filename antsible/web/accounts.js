// Local accounts on People's Accounts tab, for instance administrators: a table of accounts
// with their email, state and whether each is an administrator, each changed in its row, a form
// under it to add one with its password, and for each a temporary password (shown once, to pass
// on; it must be changed at the next sign-in) or an emailed link to choose one.

// =============================================================================
// Imports
// =============================================================================

import { actionRow, rowButton }         from "./actionrow.js";
import { confirmAction }                from "./confirm.js";
import { dataTable }                    from "./datatable.js";
import { element, setText, sayProblem } from "./dom.js";
import { checkField, input, labelled }  from "./forms.js";
import { plural }                       from "./format.js";
import { bulkOutcome }                  from "./removal.js";
import { placeUnder }                   from "./newmenu.js";
import { send }                         from "./session.js";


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
  // Who is signed in here: their own account can be neither deleted nor lose its administrator rule.
  const me = await fetch("api/session").then((reply) => (reply.ok ? reply.json() : {})).catch(() => ({}));
  const isMine = (account) => me.method === "local" && me.user === account.username;
  const said = element("p", "small");
  said.setAttribute("role", "status");
  const parts = [];
  if (!view.enabled) parts.push(element("p", "note small", "Local accounts are switched off. Switch them on under Sign-in methods, Local accounts."));
  if (view.accounts.some((account) => account.allowed === false)) {
    parts.push(element("p", "note small", "Some accounts are not let in by the access rules, so they cannot sign in. "
      + "Add local:* (every local account) or local:name under Server settings, Access, Who may sign in and view."));
  }

  // The accounts in the table engine; Edit opens a row's fields in its place, and a form under
  // the table adds one.
  function stateOf(account) {
    return [account.disabled ? "Switched off" : "", account.allowed === false ? "Not let in by the access rules" : "",
            account.must_change ? "Must choose a new password" : "",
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
    const remove = rowButton("Delete", isMine(account) ? "You cannot delete the account you are signed in with" : `Delete ${account.username}'s account`);
    remove.disabled = isMine(account);
    // The password actions, used now and then, wait under ⋯. The menu is a popover, in the
    // page's top layer, so the table's scrolling box cannot clip it; the browser closes it on
    // Escape or a click elsewhere.
    const more = rowButton("⋯", `Password actions for ${account.username}`);
    more.setAttribute("aria-label", more.title);
    const menu = element("div", "account-menu");
    menu.popover = "auto";
    menu.id = `account-menu-${account.username}`;
    more.popoverTargetElement = menu;
    menu.append(temporary, link);
    menu.addEventListener("toggle", (event) => {
      if (event.newState === "open") placeUnder(menu, more);
    });
    menu.addEventListener("click", () => menu.hidePopover());
    const buttons = element("span", "account-actions");
    buttons.append(edit, remove, more, menu);
    // The account's fields open under the table, not in its row, where the table's own
    // sideways scrolling would cut them on narrow screens.
    edit.addEventListener("click", () => {
      editing.replaceChildren(element("h3", "section-title", `Edit ${account.username}`), accountFields(account));
      editing.hidden = false;
      editing.scrollIntoView({ block: "nearest" });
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

  // An account's fields: one being changed, or (``account`` null) a new one, which needs a
  // password. An administrator box switches the account's own rule (local:<username>); one that
  // is an administrator through another rule shows it, and that rule is changed under Settings.
  function accountFields(account) {
    const form = element("div", "account-fields");
    const username = input(account?.username, "sam");
    username.disabled = Boolean(account);
    const name     = input(account?.name, "Sam Levine");
    const email    = input(account?.email, "sam@example.com", { type: "email" });
    const password = input("", account ? "Leave empty to keep it" : "", { type: "password" });
    password.autocomplete = "new-password";
    let mustChange = !account;
    let admin      = Boolean(account?.admin_rule);
    let off        = Boolean(account?.disabled);
    const adminBox = checkField("Administrator", account?.admin || false, (on) => { admin = on; },
                                "Changes settings and accounts, and may do anything");
    const throughOther = Boolean(account?.admin && !account.admin_rule);
    if (throughOther) {
      adminBox.querySelector("input").disabled = true;
      adminBox.querySelector(".help").textContent = "Through another rule; change it under Settings, Access";
    }
    form.append(
      labelled("Username", username, "Lowercase letters, digits, dots, dashes and _", { required: !account }),
      labelled("Name", name),
      labelled("Email", email, "For emailed links to choose a password"),
      labelled(account ? "New password" : "Password", password, "At least 15 characters", { required: !account }),
      checkField("Must choose their own at the next sign-in", mustChange, (on) => { mustChange = on; }),
      adminBox,
      checkField("Switched off", off, (on) => { off = on; }, "Cannot sign in while switched off"));
    const save = button(account ? "Save" : "Add the account", true);
    save.title = account ? `Save ${account.username}` : "Make the account with this password";
    const buttons = element("div", "account-form-buttons");
    buttons.append(save);
    if (account) {
      const cancel = button("Cancel");
      cancel.addEventListener("click", () => drawAccounts(holder));
      buttons.append(cancel);
    }
    form.append(buttons);
    const submit = () => saveAccount({
      username: username.value.trim(), name: name.value.trim(), email: email.value.trim(), disabled: off,
      ...(password.value ? { password: password.value, must_change: mustChange } : {}),
      ...(throughOther ? {} : { admin }),
    });
    save.addEventListener("click", submit);
    for (const field of [username, name, email, password]) {
      field.addEventListener("keydown", (event) => { if (event.key === "Enter") submit(); });
    }
    if (account) queueMicrotask(() => name.focus());
    return form;
  }

  // Several accounts at once, one request each: what went and why the rest did not.
  async function eachAccount(rows, ask) {
    const refused = [];
    let done = 0;
    for (const account of rows) {
      const result = await ask(account);
      if (result.ok) done += 1;
      else refused.push(`${account.username}: ${result.body.error ?? "refused"}`);
    }
    return { done, refused };
  }

  const accountList = (rows) => {
    const list = element("ul", "small removal-list");
    list.append(...rows.slice(0, 20).map((account) => element("li", "", account.username)));
    if (rows.length > 20) list.append(element("li", "muted", `and ${rows.length - 20} more`));
    return list;
  };

  async function deleteAccounts(rows, skipped) {
    const detail = element("div");
    detail.append(accountList(rows), element("p", "small muted", "They are signed out and can no longer sign in. This cannot be undone."));
    if (!await confirmAction(`Delete ${plural(rows.length, "account")}?`, detail, `Delete ${plural(rows.length, "account")}`, "Keep them")) return false;
    const { done, refused } = await eachAccount(rows, (account) => send("api/accounts/delete", { username: account.username }));
    await drawAccounts(holder);
    setText(said, bulkOutcome(`Deleted ${plural(done, "account")}.`, "account", [[skipped, "your own account"], [refused.length, `refused (${refused.join("; ")})`]]));
    return true;
  }

  // The Administrator box of each ticked account, as the Edit form sets it; the account's other
  // fields are sent as they are, since a save writes them all.
  async function setAdministrators(rows, skipped, on) {
    const detail = element("div");
    detail.append(accountList(rows), element("p", "small muted", on ? "They can change settings and accounts, and may do anything."
      : "They lose their own administrator rule."));
    const verb = on ? "Make administrator" : "Remove administrator";
    if (!await confirmAction(`${on ? "Make" : "Stop"} ${plural(rows.length, "account")} ${on ? "administrators" : "being administrators"}?`, detail, verb, "Cancel", false)) return false;
    const { done, refused } = await eachAccount(rows, (account) => send("api/accounts/save", {
      username: account.username, name: account.name ?? "", email: account.email ?? "", disabled: Boolean(account.disabled), admin: on }));
    await drawAccounts(holder);
    setText(said, bulkOutcome(`${plural(done, "account")} ${on ? "made administrators" : "no longer administrators"}.`, "account",
      [[skipped, on ? "already administrators, administrators through another rule, or your own" : "not administrators through their own rule, or your own"],
       [refused.length, `refused (${refused.join("; ")})`]]));
    return true;
  }

  const tableHolder = element("div", "accounts-table");
  const editing     = element("div", "account-editing");
  editing.hidden    = true;
  dataTable(tableHolder, view.accounts, {
    id: "accounts", search: "Find accounts", noun: "account", rowKey: (account) => account.username, sort: "username",
    columns: [
      { key: "username", label: "Username", fixed: true, value: (account) => account.username, className: "mono" },
      { key: "name", label: "Name", value: (account) => account.name || "" },
      { key: "email", label: "Email", value: (account) => account.email || "" },
      { key: "admin", label: "Administrator", value: (account) => (account.admin ? "Yes" : ""),
        render: (account) => element("span", "small", account.admin ? "Yes" : "") },
      { key: "state", label: "State", value: stateOf,
        render: (account) => element("span", `small${account.disabled || account.allowed === false || account.must_change || !account.has_password ? " account-flag" : " muted"}`, stateOf(account)) },
    ],
    filters: [{ key: "state", label: "State", all: "Every state", options: () => [["on", "Can sign in"], ["off", "Switched off"],
                                                                                 ["change", "Must choose a new password"], ["none", "No password yet"]],
                match: (account, value) => ({ on: !account.disabled && !account.must_change && account.has_password, off: account.disabled,
                                              change: account.must_change, none: !account.has_password })[value] }],
    actions: accountActions,
    select: {
      label: (account) => account.username,
      actions: [
        { text: "Make administrator", title: "Give each ticked account its own administrator rule", allowed: (account) => !account.admin && !isMine(account),
          run: (rows, skipped) => setAdministrators(rows, skipped, true) },
        { text: "Remove administrator", title: "Take away the ticked accounts' own administrator rule",
          allowed: (account) => account.admin && account.admin_rule && !isMine(account), run: (rows, skipped) => setAdministrators(rows, skipped, false) },
        { text: "Delete", title: "Delete the ticked accounts, never your own; this cannot be undone", danger: true,
          allowed: (account) => !isMine(account), run: deleteAccounts },
      ],
    },
    empty: view.enabled ? "No local accounts yet." : "No local accounts.", howTo: "accounts/local-accounts", noMatch: "No account matches.",
  });
  const adding = view.enabled ? [element("h3", "section-title", "Add an account"), accountFields(null)] : [];
  parts.push(element("h3", "section-title", "Local accounts"), tableHolder, editing, ...adding, said,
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
    const since = minutes < 1 ? "just now" : minutes < 90 ? `${plural(minutes, "minute")} ago` : `${plural(Math.round(minutes / 60), "hour")} ago`;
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
