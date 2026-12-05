// The people and teams an organization names, as suggestions for fields that name them
// (approvers, email recipients, team members): the people the server knows (local accounts the
// organization admits, those its rules name, you), and each team as team:<name>. Read once per page.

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

// The suggestions for an organization: ``options`` (what may be picked) and ``labels`` (how each
// reads). ``known`` are the server's {id, label} identities, ``teams`` the team names, and
// ``extra`` more ids or {id, label} (what a form is editing); a rule with * names many and is
// no suggestion.
export function suggestionsOf({ known = [], teams = [], extra = [] }) {
  const labels = {};
  const options = [];
  const add = (item, label = "") => {
    const id = typeof item === "string" ? item : item.id;
    if (id.includes("*") || id === "everyone" || options.includes(id)) return;
    options.push(id);
    if (typeof item === "object" ? item.label : label) labels[id] = typeof item === "object" ? item.label : label;
  };
  for (const item of known) add(item);
  for (const item of extra) add(item);
  for (const name of teams) add(`team:${name}`, `Team ${name}`);
  return { options, labels };
}

// What a typed name stands for: a bare name (pat) that matches exactly one suggestion's name
// (local:pat, or a label starting with it) is that suggestion; anything else is as typed.
export function resolvePrincipal(text, { options = [], labels = {} } = {}) {
  const typed = text.trim();
  if (!typed || /[:@\s]/.test(typed)) return typed;
  const word  = typed.toLowerCase();
  const found = options.filter((id) => !id.startsWith("team:") && (id.slice(id.indexOf(":") + 1).toLowerCase() === word
    || (labels[id] ?? "").toLowerCase().split(" (")[0] === word));
  return found.length === 1 ? found[0] : typed;
}

export function principalsOf(organization) {
  if (!known.has(organization)) {
    known.set(organization, fetch(inOrganization("api/people", organization))
      .then((reply) => (reply.ok ? reply.json() : {}))
      .then((people) => suggestionsOf({
        known: people.known ?? [], extra: (people.members ?? []), teams: Object.keys(people.teams ?? {}),
      }))
      .catch(() => ({ options: [], labels: {} })));
  }
  return known.get(organization);
}

// Accepts a typed name that looks like a person, group, team or address; says why not otherwise.
export function fitsPrincipal(text) {
  return PRINCIPAL.test(text) || "Not a known person: pick one from the list, or type pam:sam, oidc:sam, ldap:@ops, team:web or an address";
}

// A picker of people, groups, teams and addresses: the organization's as suggestions, and
// any other that looks like one typed in.
export function pickPeople(organization, { chosen, change, placeholder = "Search people and teams, or type an address", label = "Add" }) {
  const holder = element("div");
  let current  = [...chosen];
  const draw = (found) => holder.replaceChildren(pickMany({
    options: found.options, labels: found.labels, chosen: current, change: (list) => { current = list; change(list); },
    placeholder, label, free: fitsPrincipal, resolve: (text) => resolvePrincipal(text, found),
    none: "Type a person, group, team or address",
  }));
  draw({ options: [], labels: {} });
  principalsOf(organization).then(draw);
  return holder;
}
