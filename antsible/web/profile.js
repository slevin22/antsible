// The Profile page: who you are and how you signed in, your password (local accounts), your
// accent for each organization you are in, how the editor opens, and your panel layouts.
// Everything here is yours alone, kept in your preferences file or your account.

// =============================================================================
// Imports
// =============================================================================

import { accentRow, syncAccent }                     from "./accent.js";
import { actionRow, rowButton }                      from "./actionrow.js";
import { drawBackdrops }                             from "./backdrop.js";
import { addFact, element, pageParts, say }          from "./dom.js";
import { drawNavbar, layoutChooser }                 from "./navbar.js";
import { chosenOrganization, hasOrganizations, readOrganizations } from "./orgs.js";
import { resetPanels }                               from "./panels.js";
import { fetchJson, readSession, send, signOut }     from "./session.js";
import { drawTokens }                                from "./tokenpanel.js";


// =============================================================================
// Constants
// =============================================================================

const page = pageParts(["tokens", "you", "sign-out", "password-part", "password-form", "current-password",
                        "new-password", "new-password-again", "password-said", "accents",
                        "vim-keys", "show-diff", "reset-panels", "panels-said", "subscriptions-part", "bar-layout",
                        "subscriptions"]);

const WHEN = { failure: "When it fails", fixed: "When it works again", always: "After every run" };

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
  return value ? value[0].toUpperCase() + value.slice(1) : "Professional";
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


function drawSubscriptions(kept) {
  page.subscriptions.replaceChildren(...(kept.length ? kept.map((item) => {
    const remove = rowButton("Stop", "Stop emailing you about it");
    remove.addEventListener("click", async () => {
      const left = kept.filter((entry) => entry !== item);
      const result = await send("api/preferences/options", { options: { subscriptions: left.length ? left : null } });
      if (result.ok) drawSubscriptions(result.body.options.subscriptions ?? []);
    });
    const [kind, place] = item.thing.split(":");
    return actionRow({ actions: [remove], label: place, body: [element("span", "home-run-name mono", place),
      element("span", "small muted", `${kind === "workflow" ? "Workflow" : "Template"} · ${WHEN[item.when ?? "failure"]}`)] });
  }) : [element("p", "empty", "None yet.")]));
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
  page["subscriptions-part"].hidden = session.method !== "local";
  drawSubscriptions(preferences.options?.subscriptions ?? []);
  wirePassword();
  await drawAccents(organizations);
  drawTokens(page.tokens, organizations).catch(() => {});

  const vim = Boolean(preferences.options?.vim_keys);
  page["vim-keys"].checked = vim;
  keepVimHere(vim);
  page["vim-keys"].addEventListener("change", async () => {
    const on = page["vim-keys"].checked;
    keepVimHere(on);
    await send("api/preferences/options", { options: { vim_keys: on || null } });
  });

  page["show-diff"].checked = Boolean(preferences.options?.show_diff);
  page["show-diff"].addEventListener("change", () => send("api/preferences/options", { options: { show_diff: page["show-diff"].checked || null } }));

  page["bar-layout"].replaceChildren(layoutChooser());
  page["reset-panels"].addEventListener("click", async () => {
    const result = await resetPanels();
    say(page["panels-said"], result.ok ? "Done. Each page opens with its usual layout from now on." : "They could not be reset.");
  });
}

start().catch((error) => addFact(page.you, "Problem", `Your profile could not be read: ${error.message}`));
