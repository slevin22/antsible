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
  return { ok: response.ok, status: response.status, body: reply };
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
