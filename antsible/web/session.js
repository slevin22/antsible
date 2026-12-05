// Who is signed in, and requests that change something.

// =============================================================================
// Core logic
// =============================================================================

export async function readSession() {
  const response = await fetch("api/session");
  return response.json();
}

// Send a change. The extra header proves the request came from one of these pages. It never
// throws: a server out of reach, or a reply that is not JSON, comes back as a refusal with a
// message the page can show.
export async function send(path, body) {
  let response;
  try {
    response = await fetch(path, {
      method : "POST",
      headers: { "Content-Type": "application/json", "X-Antsible": "1" },
      body   : JSON.stringify(body),
    });
  } catch {
    return { ok: false, status: 0, body: { error: "The server could not be reached. Check the connection and try again." } };
  }
  let reply;
  try {
    reply = await response.json();
  } catch {
    reply = response.ok ? {} : { error: `The server said ${response.status}.` };
  }
  if (!response.ok && typeof reply?.error !== "string") reply = { ...reply, error: `The server said ${response.status}.` };
  if (response.status === 401 && reply.sign_in_again) signInAgain(reply.error);
  return { ok: response.ok, status: response.status, body: reply };
}

// A change refused because this sign-in may no longer change anything (a temporary password to
// change, signed out, or access the rules took away): said once in a dialog, so it is never only
// a word beside the page's title while nothing seems to happen. Signing in opens a new tab, so
// what is being changed here stays.
let toldSignIn = false;
function signInAgain(why) {
  if (toldSignIn || typeof document === "undefined" || !document.body) return;
  toldSignIn = true;
  const dialog = document.createElement("dialog");
  dialog.className = "confirm-dialog";
  const words  = document.createElement("div");
  words.className = "confirm-words";
  const head   = document.createElement("h2");
  head.textContent = "Nothing was changed";
  const text   = document.createElement("p");
  text.textContent = why;
  words.append(head, text);
  const actions = document.createElement("div");
  actions.className = "form-actions";
  const go    = document.createElement("a");
  go.className = "button button-primary";
  // A temporary password leads to changing it; anything else, to signing in.
  const change = why.startsWith("Change your temporary password");
  go.textContent = change ? "Change the password" : "Sign in again";
  go.href    = change ? "login.html?change" : "login.html";
  go.target  = "_blank";
  go.rel     = "noopener";
  go.title   = "Opens in a new tab, so your changes here stay. Then try again here.";
  const close = document.createElement("button");
  close.className = "button";
  close.type = "button";
  close.textContent = "Close";
  close.addEventListener("click", () => dialog.close());
  go.addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", () => { dialog.remove(); toldSignIn = false; });
  actions.append(go, close);
  dialog.append(words, actions);
  document.body.append(dialog);
  dialog.showModal();
}

// This page as signing in returns to it: its name, query and fragment (the tab or item shown).
export function here() {
  const name = location.pathname.split("/").pop();
  return `${name.endsWith(".html") ? name : ""}${location.search}${location.hash}`;
}

// After signing in, the sign-in page returns to ``next`` (by default this page): one of
// Antsible's own pages only.
export function goToLogin(next = here()) {
  location.href = next ? `login.html?next=${encodeURIComponent(next)}` : "login.html";
}

// Read JSON from the server. Signed out, it goes to sign in and comes back to this page.
export async function fetchJson(path) {
  const response = await fetch(path);
  if (response.status === 401) goToLogin();
  if (!response.ok) throw new Error(String(response.status));
  return response.json();
}

// One of Antsible's own pages (or Home), with its query and fragment; the server checks the
// same (routes/auth.py, OWN_PAGE).
const OWN_PAGE = /^(?:[a-z][a-z-]*\.html)?(?:\?[^#\s\\]*)?(?:#[^\s\\]*)?$/;

// Where to go after signing in. A fragment the server's redirect left on the sign-in page's
// own address (a tab, say) goes along when ``next`` has none.
export function returnAddress(search = location.search, hash = location.hash) {
  let next = new URLSearchParams(search).get("next") ?? "";
  if (!next.includes("#") && hash && !hash.startsWith("#reset=")) next += hash;
  return next && OWN_PAGE.test(next) ? `./${next}` : "./";
}

export async function signOut() {
  await send("api/logout", {});
  location.href = "./";
}
