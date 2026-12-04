// The people and teams an organization names, as suggestions for fields that name them
// (approvers, email recipients, team members): its member rules that name one person, and
// each team as team:<name>. Read once per page.

// =============================================================================
// Imports
// =============================================================================

import { element }        from "./dom.js";
import { inOrganization } from "./orgs.js";
import { pickMany }       from "./pickmany.js";


// =============================================================================
// Constants
// =============================================================================

const known = new Map();

// What a recipient may be: a person (method:name), a group (method:@group), a team, or an
// address.
export const PRINCIPAL = /^(?:[a-z]+:@?[A-Za-z0-9_.@-]+|team:[A-Za-z0-9_.-]+|[^\s@,]+@[^\s@,]+\.[^\s@,]+)$/;


// =============================================================================
// Core logic
// =============================================================================

export function principalsOf(organization) {
  if (!known.has(organization)) {
    known.set(organization, fetch(inOrganization("api/people", organization))
      .then((reply) => (reply.ok ? reply.json() : { members: [], teams: {} }))
      .then((people) => [...people.members.filter((rule) => !rule.includes("*") && rule !== "everyone"),
                         ...Object.keys(people.teams ?? {}).map((name) => `team:${name}`)])
      .catch(() => []));
  }
  return known.get(organization);
}

// Accepts a typed name that looks like a person, group, team or address; says why not otherwise.
export function fitsPrincipal(text) {
  return PRINCIPAL.test(text) || "Not a person (pam:sam, oidc:sam), group (ldap:@ops, oidc:@ops), team (team:web) or address";
}

// A picker of people, groups, teams and addresses: the organization's as suggestions, and
// any other that looks like one typed in.
export function pickPeople(organization, { chosen, change, placeholder = "Search people and teams, or type an address", label = "Add" }) {
  const holder = element("div");
  let current  = [...chosen];
  const draw = (options) => holder.replaceChildren(pickMany({
    options, chosen: current, change: (list) => { current = list; change(list); }, placeholder, label,
    free: fitsPrincipal, none: "Type a person, group, team or address",
  }));
  draw([]);
  principalsOf(organization).then(draw);
  return holder;
}
