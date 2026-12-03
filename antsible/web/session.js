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

// After signing in, the sign-in page returns to ``next``: one of Antsible's own pages only.
export function goToLogin(next = "") {
  location.href = next ? `login.html?next=${encodeURIComponent(next)}` : "login.html";
}

// Read JSON from the server. Signed out, it goes to sign in and comes back to this page.
export async function fetchJson(path) {
  const response = await fetch(path);
  if (response.status === 401) {
    const page = location.pathname.split("/").pop();
    goToLogin(page.endsWith(".html") ? `${page}${location.search}` : "");
  }
  if (!response.ok) throw new Error(String(response.status));
  return response.json();
}

const OWN_PAGE = /^[a-z][a-z-]*\.html(?:\?[\w=&%.-]*)?$/;

export function returnAddress() {
  const next = new URLSearchParams(location.search).get("next") ?? "";
  return OWN_PAGE.test(next) ? next : "./";
}

export async function signOut() {
  await send("api/logout", {});
  location.href = "./";
}
