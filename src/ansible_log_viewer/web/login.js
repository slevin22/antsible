// The sign-in page.

// =============================================================================
// Imports
// =============================================================================

import { drawBackdrops }      from "./backdrop.js";
import { element, setText }  from "./dom.js";
import { readSession, returnAddress, send } from "./session.js";


// =============================================================================
// Constants
// =============================================================================

const PROBLEMS = {
  failed     : "Sign-in failed, or this account is not allowed here.",
  unavailable: "That sign-in method is not working right now.",
};

const page = Object.fromEntries(
  ["problem", "oidc", "password-form", "method-row", "method", "username", "password", "setup",
   "setup-form", "code"].map((id) => [id, document.getElementById(id)]));


// =============================================================================
// Core logic
// =============================================================================

function showProblem(text) {
  page.problem.hidden = !text;
  setText(page.problem, text ?? "");
}

async function submit(path, body, destination) {
  showProblem(null);
  const result = await send(path, body);
  if (result.ok) location.href = destination;
  else           showProblem(result.body.error);
}

function showMethods(session) {
  page.oidc.hidden = !session.oidc;
  setText(page.oidc, session.oidc ?? "");
  page["password-form"].hidden = !session.methods.length;
  page["method-row"].hidden    = session.methods.length < 2;
  page.method.replaceChildren(...session.methods.map((method) => {
    const option = element("option", "", method.label);
    option.value = method.id;
    return option;
  }));
  page.setup.open = !session.oidc && !session.methods.length;
}

async function start() {
  const session = await readSession();
  showMethods(session);
  const problem = new URLSearchParams(location.search).get("problem");
  if (!session.secure) {
    showProblem("Signing in needs HTTPS. This page was opened over an unencrypted connection.");
  } else if (Object.hasOwn(PROBLEMS, problem ?? "")) {
    showProblem(PROBLEMS[problem]);
  }
}


// =============================================================================
// Entry Point
// =============================================================================

page["password-form"].addEventListener("submit", (event) => {
  event.preventDefault();
  const { method, username, password } = page;
  submit("api/login", { method: method.value, username: username.value, password: password.value },
         returnAddress())
    .finally(() => { password.value = ""; });
});
page["setup-form"].addEventListener("submit", (event) => {
  event.preventDefault();
  submit("api/setup", { code: page.code.value.trim() }, "settings.html")
    .finally(() => { page.code.value = ""; });
});
start();

drawBackdrops();
