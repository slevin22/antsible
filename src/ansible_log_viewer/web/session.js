// Who is signed in, and requests that change something.

// =============================================================================
// Core logic
// =============================================================================

export async function readSession() {
  const response = await fetch("api/session");
  return response.json();
}

// Send a change. The extra header proves the request came from one of these pages.
export async function send(path, body) {
  const response = await fetch(path, {
    method : "POST",
    headers: { "Content-Type": "application/json", "X-Antsible": "1" },
    body   : JSON.stringify(body),
  });
  return { ok: response.ok, status: response.status, body: await response.json() };
}

export function goToLogin() {
  location.href = "login.html";
}

export async function signOut() {
  await send("api/logout", {});
  location.href = "./";
}
