// Server settings, Secret integrations: one card for each outside manager a credential may keep
// its secret in, saying what it does, whether this server offers it (a switch, saved in
// instance.yml), whether it can work here, and which organizations have connected it. Each
// organization still connects its own account on its Credentials page; the switch only says
// whether the integration is offered at all.

// =============================================================================
// Imports
// =============================================================================

import { element, linkTo, setText } from "./dom.js";
import { plural }                   from "./format.js";
import { saveInstanceChange }       from "./instanceform.js";
import { inOrganization }           from "./orgs.js";
import { fetchJson }                from "./session.js";


// =============================================================================
// Constants
// =============================================================================

// What each integration does, in a sentence; and how it is set up, when it is built.
const ABOUT = {
  onepassword: "Credentials keep op://vault/item/field references instead of secrets; each run reads them with the organization's own 1Password service account, through 1Password's op command.",
  cyberark: "Credentials would keep a reference to a CyberArk safe and object, read through the Central Credential Provider's REST API with a client certificate.",
};


// =============================================================================
// Helpers
// =============================================================================

// Whether the integration can work on this server, in a sentence.
export function readiness(item) {
  if (!item.built) return "Coming in a later release.";
  if (item.id === "onepassword") {
    if (!item.installed) return "1Password's op command is not installed on this server, so nothing kept in 1Password can be read.";
    return item.version ? `Ready: op ${item.version} is installed.` : "Ready: op is installed.";
  }
  return "";
}

// Who has connected it, in a sentence (the names follow as links).
export function connectedText(item) {
  if (!item.built) return "";
  const count = item.organizations.length;
  return count ? `Connected by ${plural(count, "organization")}:` : "No organization has connected it yet.";
}

// The switch's words: what it does now.
export const switchText = (on) => (on ? "Offered: organizations may connect it" : "Switched off: not offered, and nothing kept in it is read");

function card(item, change) {
  const node = element("section", "integration-card");
  node.dataset.integration = item.id;
  const head = element("div", "integration-head");
  const title = element("h3", "", item.name);
  const toggle = element("input");
  toggle.type = "checkbox";
  toggle.setAttribute("role", "switch");
  toggle.checked = Boolean(item.offered);
  toggle.disabled = !item.built;
  toggle.setAttribute("aria-label", `Offer ${item.name}`);
  const words = element("span", "small", item.built ? switchText(item.offered) : "Not available yet");
  const label = element("label", "integration-switch");
  label.append(toggle, words);
  toggle.addEventListener("change", () => change(item, toggle));
  head.append(title, label);
  node.append(head, element("p", "small", ABOUT[item.id] ?? ""), element("p", `small ${item.built && !item.installed ? "failed" : "muted"}`, readiness(item)));
  if (item.built) {
    const who = element("p", "small", connectedText(item));
    for (const [index, organization] of item.organizations.entries()) {
      who.append(index ? ", " : " ", linkTo(organization.name, inOrganization("credentials.html", organization.slug),
        `Open ${organization.name}'s Credentials page, where it connects its own account`));
      if (!organization.token_set) who.append(" (its token is not set yet)");
    }
    node.append(who);
  }
  return node;
}


// =============================================================================
// Core logic
// =============================================================================

// Draw the integrations into ``node``.
export async function drawIntegrations(node) {
  setText(node, "Reading…");
  let found, orgs;
  try {
    [found, orgs] = await Promise.all([fetchJson("api/settings/integrations"), fetchJson("api/orgs")]);
  } catch (error) {
    setText(node, `The integrations could not be read: ${error.message}`);
    return;
  }
  const said   = element("p", "small");
  said.setAttribute("role", "status");
  const review = element("div", "builder");
  review.hidden = true;
  const cards  = element("div", "integration-cards");
  const change = async (item, toggle) => {
    toggle.disabled = true;
    setText(said, "Saving…");
    await saveInstanceChange(review, orgs, (draft) => {
      // On is what a setting left out means, so on is written by leaving it out.
      if (toggle.checked) delete draft.integrations[item.id];
      else draft.integrations[item.id] = false;
    }, (saved) => {
      review.hidden = true;
      if (saved) drawIntegrations(node).then(() => setText(node.querySelector("[role=status]"),
        `${item.name} is ${toggle.checked ? "offered again" : "switched off"}. Saved in instance.yml.`));
      else drawIntegrations(node);
    });
    // Something stood in the way: the review shows the change and why.
    if (review.childElementCount) review.hidden = false;
  };
  cards.append(...found.integrations.map((item) => card(item, change)));
  node.replaceChildren(
    element("p", "small muted", "Outside managers a credential may keep its secret in. Each organization connects its own account on its Credentials page; switching one off here stops it being offered anywhere, and nothing kept in it is read until it is switched on again. Nothing is removed. Saved in instance.yml."),
    said, cards, review);
}
