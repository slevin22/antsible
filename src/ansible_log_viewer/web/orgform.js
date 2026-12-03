// Changing who is in an organization and what they may do: its members, teams and grants. The
// form only writes org.yml, through the code editor, which checks it against the whole config
// (a grant on a project that does not exist, say) and shows the change before saving.

// =============================================================================
// Imports
// =============================================================================

import { element }        from "./dom.js";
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

function labelled(text, control, help = "") {
  const label = element("label", "form-field");
  label.append(element("span", "name", text), control, element("span", "help", help));
  return label;
}

function input(value, placeholder = "", list = "") {
  const box = element("input", "field");
  box.value = value ?? "";
  box.placeholder = placeholder;
  box.spellcheck = false;
  if (list) box.setAttribute("list", list);
  return box;
}

const words = (text) => text.split(/[,\n]/).map((item) => item.trim()).filter(Boolean);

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
  const things = element("datalist");
  things.id = "org-targets";
  things.append(...targets.map((target) => { const option = element("option"); option.value = target; return option; }));
  lists.append(principals, things);

  const name = input(draft.name, "Web team");
  name.addEventListener("input", () => { draft.name = name.value; });
  const about = input(draft.description, "What the organization looks after");
  about.addEventListener("input", () => { draft.description = about.value; });
  const accent = element("div", "accent-field");
  const picker = element("input", "accent-picker");
  picker.type  = "color";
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
  head.append(labelled("Name", name), labelled("Description", about),
              labelled("Accent", accent, "Shown in every color scheme, so each organization is easy to tell apart. People may choose their own."));

  const members = element("textarea", "field");
  members.rows  = 4;
  members.value = draft.members.join("\n");
  members.spellcheck = false;
  members.addEventListener("input", () => { draft.members = words(members.value); drawPrincipals(); });
  const teams  = element("div", "repo-rows");
  const grants = element("div", "repo-rows");
  const addTeam  = element("button", "button", "Add a team");
  const addGrant = element("button", "button", "Add a grant");
  const save = element("button", "button-primary", "Review and save");
  const text = element("button", "button", "Edit org.yml as text");
  const quit = element("button", "button", "Cancel");
  const actions = element("div", "form-actions");
  actions.append(save, text, quit);
  container.replaceChildren(lists, head,
    labelled("Members", members, "One per line: pam:sam, ldap:@admins (a group), or everyone"),
    element("h3", "section-title", "Teams"), teams, addTeam,
    element("h3", "section-title", "Grants"), grants, addGrant, actions);

  function drawPrincipals() {
    const known = [...draft.members, ...draft.teams.filter((team) => team.name).map((team) => `team:${team.name}`), "everyone"];
    principals.replaceChildren(...[...new Set(known)].map((name) => { const option = element("option"); option.value = name; return option; }));
  }

  function drawTeams() {
    teams.replaceChildren(...draft.teams.map((team, index) => {
      const row  = element("div", "repo-row team-row");
      const name = input(team.name, "web-ops");
      name.addEventListener("input", () => { team.name = name.value.trim(); drawPrincipals(); });
      const who = input(team.members.join(", "), "pam:sam, pam:pat");
      who.addEventListener("input", () => { team.members = words(who.value); });
      const remove = element("button", "button", "Remove");
      remove.type = "button";
      remove.addEventListener("click", () => { draft.teams.splice(index, 1); drawTeams(); drawPrincipals(); });
      row.append(labelled("Team", name), labelled("Members", who, "Separated by commas"), remove);
      return row;
    }));
  }

  function drawGrants() {
    grants.replaceChildren(...draft.grants.map((grant, index) => {
      const row = element("div", "repo-row grant-row");
      const to  = input(grant.to, "team:web-ops", principals.id);
      to.addEventListener("input", () => { grant.to = to.value.trim(); });
      const level = element("select", "field");
      level.append(...LEVELS.map(([value, label]) => { const option = element("option", "", label); option.value = value; return option; }));
      level.value = grant.can;
      level.addEventListener("change", () => { grant.can = level.value; });
      const on = input(grant.on.join(", "), "projects, project:Website", things.id);
      on.addEventListener("input", () => { grant.on = words(on.value); });
      const remove = element("button", "button", "Remove");
      remove.type = "button";
      remove.addEventListener("click", () => { draft.grants.splice(index, 1); drawGrants(); });
      row.append(labelled("Who", to), labelled("Can", level, "Each level includes those before"),
                 labelled("On", on, "all, projects, project:Name, key:name…"), remove);
      return row;
    }));
  }

  addTeam.addEventListener("click", () => { draft.teams.push({ name: "", members: [] }); drawTeams(); });
  addGrant.addEventListener("click", () => { draft.grants.push({ to: "", can: "view", on: [] }); drawGrants(); });
  quit.addEventListener("click", () => done(false));

  async function openText(fromForm) {
    const path = people.file;
    const response = await fetch(inOrganization(`api/config/file?path=${encodeURIComponent(path)}`, organization));
    const file = response.ok ? await response.json() : { text: "", base: "" };
    openEditor(container, organization, { ...file, path }, done, fromForm ? orgYaml(draft) : null);
  }
  save.addEventListener("click", () => openText(true));
  text.addEventListener("click", () => openText(false));

  drawPrincipals();
  drawTeams();
  drawGrants();
}
