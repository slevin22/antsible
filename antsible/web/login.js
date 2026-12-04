// The sign-in page.

// =============================================================================
// Imports
// =============================================================================

import { drawBackdrops }                from "./backdrop.js";
import { element, setText, pageParts, say } from "./dom.js";
import { readSession, returnAddress, send } from "./session.js";


// =============================================================================
// Constants
// =============================================================================

const PROBLEMS = {
  failed     : "Sign-in failed, or this account is not allowed here.",
  unavailable: "That sign-in method is not working right now.",
};

const page = pageParts(["problem", "plain-http", "first-run", "setup-summary", "oidc", "password-form", "method-row", "method", "username", "password", "setup",
   "setup-form", "code", "forgot-open", "forgot-form", "forgot-username", "forgot-said", "forgot-close",
   "new-password-form", "new-password-title", "new-password-about", "current-row", "current-password",
   "new-password", "new-password-again", "current-label", "first-admin-form", "admin-username", "admin-name",
   "admin-password", "admin-password-again"]);


// =============================================================================
// Core logic
// =============================================================================

function showProblem(text) {
  say(page.problem, text);
}

function showMethods(session) {
  page.oidc.hidden = !session.oidc;
  setText(page.oidc, session.oidc ?? "");
  // The identity provider sends the browser back to the server, which returns it here.
  const back = returnAddress().slice(2);
  if (back) page.oidc.href = `auth/oidc/start?${new URLSearchParams({ next: back })}`;
  page["password-form"].hidden = !session.methods.length;
  page["method-row"].hidden    = session.methods.length < 2;
  page.method.replaceChildren(...session.methods.map((method) => {
    const option = element("option", "", method.label);
    option.value = method.id;
    return option;
  }));
  page.setup.open = !session.oidc && !session.methods.length;
  // The setup code's box is there only while a code works: on a first run, or for a while after
  // ``antsible-server setup-code`` was run on the server. Otherwise it would only be clutter.
  // An older server says nothing (undefined), and keeps the box.
  page.setup.hidden = session.setupCode === false;
  // A fresh install has no account to sign in with: the setup code is the only way in, so it
  // comes first and the password form waits.
  // Once there are accounts, the setup code is the way back in for an administrator locked out.
  if (!session.firstRun) setText(page["setup-summary"], "Use the setup code from the server");
  if (session.firstRun) {
    page["first-run"].hidden     = false;
    page["password-form"].hidden = true;
    page.setup.open              = true;
  }
}

// Choosing a new password: after a temporary one (``current`` is asked), or from an emailed
// link (``token``). Either way the form is the only thing shown.
function newPasswordForm(token) {
  for (const id of ["oidc", "password-form", "forgot-form", "setup"]) page[id].hidden = true;
  page["new-password-form"].hidden = false;
  page["current-row"].hidden = Boolean(token);
  page["current-password"].required = !token;
  setText(page["new-password-about"], token ? "Choose the password for your account. This link works once."
    : "You signed in with a temporary password. Choose your own before going on.");
  setText(page["current-label"], "Temporary password");
  page[token ? "new-password" : "current-password"].focus();
  page["new-password-form"].addEventListener("submit", async (event) => {
    event.preventDefault();
    if (page["new-password"].value !== page["new-password-again"].value) {
      showProblem("The two new passwords are not the same.");
      return;
    }
    const body = token ? { token, password: page["new-password"].value }
      : { current: page["current-password"].value, password: page["new-password"].value };
    showProblem(null);
    const result = await send(token ? "api/password/reset" : "api/account/password", body);
    for (const id of ["current-password", "new-password", "new-password-again"]) page[id].value = "";
    if (!result.ok) {
      showProblem(result.body.error);
      return;
    }
    if (token) location.reload();
    else location.href = returnAddress();
  });
}

async function start() {
  const session = await readSession();
  showMethods(session);
  page["forgot-open"].hidden = !session.canResetPassword;
  const reset = new URLSearchParams(location.hash.slice(1)).get("reset");
  // The token leaves the address (and the history) at once; the form keeps it.
  if (reset) history.replaceState(null, "", "login.html");
  if (reset) newPasswordForm(reset);
  else if (session.mustChangePassword) newPasswordForm(null);
  else if (new URLSearchParams(location.search).has("change") && session.method === "local") {
    newPasswordForm(null);
    setText(page["new-password-about"], "Choose a new password for your account. Your other signed-in browsers are signed out.");
    setText(page["current-label"], "Current password");
  }
  const problem = new URLSearchParams(location.search).get("problem");
  // HTTPS is the default; when it has been turned off, signing in still works, with a warning.
  page["plain-http"].hidden = session.secure;
  if (Object.hasOwn(PROBLEMS, problem ?? "")) {
    showProblem(PROBLEMS[problem]);
  }
}


// =============================================================================
// Entry Point
// =============================================================================

page["password-form"].addEventListener("submit", async (event) => {
  event.preventDefault();
  const { method, username, password } = page;
  showProblem(null);
  const result = await send("api/login", { method: method.value, username: username.value, password: password.value });
  password.value = "";
  if (!result.ok) showProblem(result.body.error);
  // A temporary password leads straight to choosing one's own.
  else if (result.body.mustChangePassword) newPasswordForm(null);
  else location.href = returnAddress();
});
page["forgot-open"].addEventListener("click", () => {
  page["password-form"].hidden = true;
  page["forgot-form"].hidden = false;
  page["forgot-username"].value = page.username.value;
  page["forgot-username"].focus();
});
page["forgot-close"].addEventListener("click", () => {
  page["forgot-form"].hidden = true;
  page["password-form"].hidden = false;
});
page["forgot-form"].addEventListener("submit", async (event) => {
  event.preventDefault();
  showProblem(null);
  const result = await send("api/password/forgot", { username: page["forgot-username"].value });
  if (result.ok) setText(page["forgot-said"], result.body.message);
  else showProblem(result.body.error);
});
// A setup code leads straight to making the administrator account, which is then signed in.
page["setup-form"].addEventListener("submit", async (event) => {
  event.preventDefault();
  showProblem(null);
  const result = await send("api/setup", { code: page.code.value.trim() });
  page.code.value = "";
  if (!result.ok) {
    showProblem(result.body.error);
    return;
  }
  for (const id of ["oidc", "password-form", "forgot-form", "setup"]) page[id].hidden = true;
  page["first-admin-form"].hidden = false;
  page["first-run"].hidden = true;
  page["admin-password"].focus();
});
page["first-admin-form"].addEventListener("submit", async (event) => {
  event.preventDefault();
  if (page["admin-password"].value !== page["admin-password-again"].value) {
    showProblem("The two passwords are not the same.");
    return;
  }
  showProblem(null);
  const result = await send("api/setup/admin", { username: page["admin-username"].value.trim(),
    name: page["admin-name"].value.trim(), password: page["admin-password"].value });
  if (result.ok) location.href = "./";
  else           showProblem(result.body.error);
});
start();

drawBackdrops();
