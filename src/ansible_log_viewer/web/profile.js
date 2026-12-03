// The Profile page: who you are and how you signed in, your password (local accounts), your
// accent for each organization you are in, how the editor opens, and your panel layouts.
// Everything here is yours alone, kept in your preferences file or your account.

// =============================================================================
// Imports
// =============================================================================

import { accentRow, syncAccent }                     from "./accent.js";
import { drawBackdrops }                             from "./backdrop.js";
import { addFact, pageParts, say }                   from "./dom.js";
import { drawNavbar }                                from "./navbar.js";
import { chosenOrganization, hasOrganizations, readOrganizations } from "./orgs.js";
import { resetPanels }                               from "./panels.js";
import { fetchJson, readSession, send, signOut }     from "./session.js";


// =============================================================================
// Constants
// =============================================================================

const page = pageParts(["you", "sign-out", "password-part", "password-form", "current-password",
                        "new-password", "new-password-again", "password-said", "accents",
                        "vim-keys", "reset-panels", "panels-said"]);

const METHODS     = { pam: "System account", ldap: "Directory account", oidc: "Single sign-on",
                      local: "Local account", setup: "Setup code" };
const VIM_STORAGE = "antsible-editor-vim";


// =============================================================================
// Helpers
// =============================================================================

function keepVimHere(on) {
  try {
    localStorage.setItem(VIM_STORAGE, String(on));
  } catch {
    // The preferences file keeps it all the same.
  }
}

// The scheme now shown, by name, for the accent rows.
function schemeName() {
  const value = document.documentElement.dataset.scheme ?? "";
  return value ? value[0].toUpperCase() + value.slice(1) : "Indigo";
}


// =============================================================================
// Drawing
// =============================================================================

function drawYou(session, organizations) {
  page.you.replaceChildren();
  if (!session.user) {
    addFact(page.you, "Signed in", "No: sign-in is off on this server, so everyone is the same person here.");
    return;
  }
  addFact(page.you, "Name", session.user);
  addFact(page.you, "Signed in with", METHODS[session.method] ?? session.method);
  if (session.admin) addFact(page.you, "Looks after", "This server (an administrator)");
  const named = organizations.filter((organization) => !organization.broken);
  if (hasOrganizations(organizations)) {
    addFact(page.you, "Organizations", named.map((organization) =>
      `${organization.name}${organization.admin ? " (administrator)" : ""}`).join(", "));
  }
  page["sign-out"].hidden = false;
}

function wirePassword() {
  page["password-form"].addEventListener("submit", async (event) => {
    event.preventDefault();
    if (page["new-password"].value !== page["new-password-again"].value) {
      say(page["password-said"], "The two new passwords are not the same.");
      return;
    }
    const result = await send("api/account/password", { current: page["current-password"].value,
                                                         password: page["new-password"].value });
    for (const id of ["current-password", "new-password", "new-password-again"]) page[id].value = "";
    say(page["password-said"], result.ok ? "Changed. Your other browsers are signed out." : result.body.error);
    page["password-said"].className = result.ok ? "small" : "small failed";
  });
}

async function drawAccents(organizations) {
  const named = organizations.filter((organization) => !organization.broken);
  const current = named.find((organization) => organization.slug === chosenOrganization(organizations));
  await syncAccent(current);
  page.accents.replaceChildren(...named.map((organization) =>
    accentRow(organization, schemeName, hasOrganizations(organizations) ? organization.name : "Accent")));
}


// =============================================================================
// Loading
// =============================================================================

async function start() {
  drawNavbar("profile");
  drawBackdrops();
  const [session, { organizations }, preferences] = await Promise.all([
    readSession(), readOrganizations(), fetchJson("api/preferences").catch(() => ({ options: {} }))]);
  drawYou(session, organizations);
  page["sign-out"].addEventListener("click", signOut);
  page["password-part"].hidden = session.method !== "local";
  wirePassword();
  await drawAccents(organizations);

  const vim = Boolean(preferences.options?.vim_keys);
  page["vim-keys"].checked = vim;
  keepVimHere(vim);
  page["vim-keys"].addEventListener("change", async () => {
    const on = page["vim-keys"].checked;
    keepVimHere(on);
    await send("api/preferences/options", { options: { vim_keys: on || null } });
  });

  page["reset-panels"].addEventListener("click", async () => {
    const result = await resetPanels();
    say(page["panels-said"], result.ok ? "Done. Each page opens with its usual layout from now on." : "They could not be reset.");
  });
}

start().catch((error) => addFact(page.you, "Problem", `Your profile could not be read: ${error.message}`));
