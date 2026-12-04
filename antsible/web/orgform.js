// Changing who is in an organization and what they may do: its members, teams and grants. The
// form only writes org.yml, through the code editor, which checks it against the whole config
// (a grant on a project that does not exist, say) and shows the change before saving.

// =============================================================================
// Imports
// =============================================================================

import { element, fillOptions } from "./dom.js";
import { input, labelled, backBar } from "./forms.js";
import { pickMany }       from "./pickmany.js";
import { fitsPrincipal }  from "./principals.js";
import { openEditor }     from "./editor.js";
import { inOrganization } from "./orgs.js";
import { toYaml }         from "./yamlout.js";


// =============================================================================
// Constants
// =============================================================================

const LEVELS = [["view", "View"], ["use", "Use"], ["run", "Run"], ["edit", "Edit"], ["admin", "Admin"]];


// =============================================================================
// Helpers
// =============================================================================

// What a member may be besides a person, group or team: everyone who may sign in, or every
// account of one sign-in method (local:*).
const memberFits = (text) => text === "everyone" || /^[a-z]+:\*$/.test(text) || fitsPrincipal(text);
const WIDE = { "everyone": "Everyone who may sign in", "local:*": "Every local account" };

// The organization as the text of its file.
export function orgYaml(org) {
  return `${toYaml({
    name: org.name, description: org.description, accent: org.accent || undefined,
    members: org.members,
    teams: Object.fromEntries(org.teams.filter((team) => team.name).map((team) => [team.name, team.members])),
    grants: org.grants.filter((grant) => grant.to && grant.on.length)
      .map((grant) => ({ to: grant.to, can: grant.can, on: grant.on.length === 1 ? grant.on[0] : grant.on })),
  })}\n`;
}


// =============================================================================
// Core logic
// =============================================================================

// Open the form in ``container`` for ``people`` (the People view). ``targets`` are the things
// a grant may name. ``done(saved)`` closes it.
export function openOrgForm(container, organization, people, targets, done) {
  const draft = {
    name: people.name, description: people.description ?? "", accent: people.accent ?? "", members: [...people.members],
    teams: Object.entries(people.teams).map(([name, members]) => ({ name, members: [...members] })),
    grants: people.grants.map((grant) => ({ to: grant.to, can: grant.can, on: [...grant.on] })),
  };
  const lists = element("div");
  const principals = element("datalist");
  principals.id = "org-principals";
  lists.append(principals);

  const name = input(draft.name, "Web team");
  name.addEventListener("input", () => { draft.name = name.value; });
  const about = input(draft.description, "What the organization looks after");
  about.addEventListener("input", () => { draft.description = about.value; });
  const accent = element("div", "accent-field");
  const picker = element("input", "accent-picker");
  picker.type  = "color";
  picker.title = "Choose the organization's accent color";
  picker.value = draft.accent || "#4f7cff";
  const none   = element("input");
  none.type    = "checkbox";
  none.checked = !draft.accent;
  const noneLabel = element("label", "tick");
  noneLabel.append(none, element("span", "", "None: the color scheme's own"));
  picker.addEventListener("input", () => { draft.accent = picker.value; none.checked = false; });
  none.addEventListener("change", () => { draft.accent = none.checked ? "" : picker.value; });
  accent.append(picker, noneLabel);
  const head = element("div", "builder-head");
  head.append(labelled("Name", name, "", { required: true }), labelled("Description", about),
              labelled("Accent", accent, "Shown in every color scheme, so each organization is easy to tell apart. People may choose their own."));

  // Members are chosen from the server's local accounts (shown by name, for administrators of
  // the instance, who may list them), or typed: a directory or SSO group, a PAM user.
  const members  = element("div");
  const accounts = [];
  const labels   = { ...WIDE };
  const teams  = element("div", "repo-rows");
  const grants = element("div", "repo-rows");
  const addTeam  = element("button", "button", "Add a team");
  const addGrant = element("button", "button", "Add a grant");
  const save = element("button", "button-primary", "Save");
  const look = element("button", "button", "Review the change");
  const text = element("button", "button", "Edit as text");
  const quit = element("button", "button", "Cancel");
  const actions = element("div", "form-actions");
  actions.append(save, look, text, quit);
  container.replaceChildren(backBar(() => done(false), "Leave without saving", "‹ People"), lists, head,
    labelled("Members", members, "Search the local accounts, or type a person or group: oidc:sam, oidc:@ops, ldap:@admins, pam:sam"),
    element("h3", "section-title", "Teams"), teams, addTeam,
    element("h3", "section-title", "Grants"), grants, addGrant, actions);

  function drawMembers() {
    members.replaceChildren(pickMany({
      options: [...accounts, "everyone", "local:*"], chosen: draft.members, labels, free: memberFits,
      change: (list) => { draft.members = list; drawPrincipals(); drawTeams(); },
      label: "Add a member", placeholder: "Search accounts, or type ldap:@ops", none: "Type a person or group",
    }));
  }

  function drawPrincipals() {
    const known = [...draft.members, ...accounts, ...draft.teams.filter((team) => team.name).map((team) => `team:${team.name}`), "everyone"];
    fillOptions(principals, [...new Set(known)].map((value) => [value, labels[value] ?? value]));
  }

  function drawTeams() {
    teams.replaceChildren(...draft.teams.map((team, index) => {
      const row  = element("div", "repo-row team-row");
      const name = input(team.name, "web-ops");
      name.addEventListener("input", () => { team.name = name.value.trim(); drawPrincipals(); });
      const who = pickMany({
        options: [...new Set([...draft.members, ...accounts])].filter((rule) => !rule.includes("*") && rule !== "everyone"),
        chosen: team.members, labels,
        change: (list) => { team.members = list; }, free: fitsPrincipal, label: "Add a member",
        placeholder: "Search members, or type pam:pat", none: "Type a person or group",
      });
      const remove = element("button", "button", "Remove");
      remove.type = "button";
      remove.addEventListener("click", () => { draft.teams.splice(index, 1); drawTeams(); drawPrincipals(); });
      row.append(labelled("Team", name, "", { required: true }), labelled("Members", who, "People or groups"), remove);
      return row;
    }));
  }

  function drawGrants() {
    grants.replaceChildren(...draft.grants.map((grant, index) => {
      const row = element("div", "repo-row grant-row");
      const to  = input(grant.to, "local:pat, oidc:sam, team:web-ops or oidc:@ops", { list: principals.id });
      to.addEventListener("input", () => { grant.to = to.value.trim(); });
      const level = element("select", "field");
      fillOptions(level, LEVELS);
      level.value = grant.can;
      level.addEventListener("change", () => { grant.can = level.value; });
      const on = pickMany({
        options: targets, chosen: grant.on, change: (list) => { grant.on = list; }, label: "Add what it is on",
        placeholder: "Search projects, credentials…", free: (text) => /^[A-Za-z0-9_:./* @-]+$/.test(text) || "Letters, digits and : . / * _ - only",
      });
      const remove = element("button", "button", "Remove");
      remove.type = "button";
      remove.addEventListener("click", () => { draft.grants.splice(index, 1); drawGrants(); });
      row.append(labelled("Who", to, "", { required: true }), labelled("Can", level, "Each level includes those before"),
                 labelled("On", on, "all, projects, project:Name, credential:name…", { required: true }), remove);
      return row;
    }));
  }

  addTeam.addEventListener("click", () => { draft.teams.push({ name: "", members: [] }); drawTeams(); });
  addGrant.addEventListener("click", () => { draft.grants.push({ to: "", can: "view", on: [] }); drawGrants(); });
  quit.addEventListener("click", () => done(false));

  // `direct` saves at once when nothing stands in the way (Save); without it the change is shown first.
  async function openText(fromForm, direct = false) {
    const path = people.file;
    const response = await fetch(inOrganization(`api/config/file?path=${encodeURIComponent(path)}`, organization));
    const file = response.ok ? await response.json() : { text: "", base: "" };
    openEditor(container, organization, { ...file, path }, done, fromForm ? orgYaml(draft) : null, null,
               { review: fromForm, direct });
  }
  save.addEventListener("click", () => openText(true, true));
  look.addEventListener("click", () => openText(true));
  text.addEventListener("click", () => openText(false));

  drawMembers();
  drawPrincipals();
  drawTeams();
  drawGrants();
  fetch("api/accounts").then((reply) => (reply.ok ? reply.json() : null)).then((view) => {
    if (!view) return;
    for (const account of view.accounts) {
      const rule = `local:${account.username}`;
      accounts.push(rule);
      labels[rule] = account.name ? `${account.name} · ${rule}` : rule;
    }
    drawMembers();
    drawPrincipals();
    drawTeams();
  }).catch(() => {});
}
