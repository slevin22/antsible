// The People page: an organization's members and teams in one table (each person rule and team
// with its level on the organization, and a column to add for each project, where a level says
// why), and a table of the grants behind those levels.

// =============================================================================
// Imports
// =============================================================================

import { drawAccounts }                                      from "./accounts.js";
import { actionRow, rowButton }                              from "./actionrow.js";
import { drawBackdrops }                                     from "./backdrop.js";
import { dataTable }                                         from "./datatable.js";
import { element, setText, pageParts }                                   from "./dom.js";
import { drawNavbar }                                        from "./navbar.js";
import { openOrgForm }                                       from "./orgform.js";
import { chosenOrganization, inOrganization, readOrganizations } from "./orgs.js";
import { startPanels }                                       from "./panels.js";
import { fetchJson, readSession, send }                      from "./session.js";
import { plural, dateText }                                            from "./format.js";


// =============================================================================
// Constants
// =============================================================================

const page = pageParts(["paused", "paused-list", "count", "edit-people", "grid-holder", "why", "grants-part", "grants-table", "people-form",
                        "people-tabs", "organization-view", "accounts-view", "accounts"]);

const LEVEL_TEXT = { view: "View", use: "Use", run: "Run", edit: "Edit", admin: "Admin" };
const LEVELS     = Object.keys(LEVEL_TEXT);
const INSTANCE_ADMIN = "Instance administrator (everything)";

let organization = "";
let people       = null;
// Server administrators also get every account, to mark members and open the Accounts tab.
let accounts     = null;
// The two tables, made once and drawn again with each answer, so their choices stay.
let membersTable = null;
let grantsTable  = null;


// =============================================================================
// Helpers
// =============================================================================

// What a member rule means, for its chip's tooltip.
function ruleMeaning(rule) {
  if (rule === "everyone") return "Everyone who may sign in";
  const [kind, name = ""] = rule.split(/:(.*)/s);
  const way = { local: "a local account", pam: "the server's own accounts (PAM)", ldap: "LDAP", oidc: "single sign-on" }[kind] ?? kind;
  if (name.startsWith("@")) return `Everyone in the group ${name.slice(1)}, through ${way}`;
  if (name.includes("*")) return `Anyone whose name matches ${name}, through ${way}`;
  return `${name}, signing in with ${way}`;
}

// Account, team, everyone, or a rule that names many (a group, or a name with a wildcard).
function kindOf(principal) {
  if (principal === "everyone") return "Everyone";
  if (principal.startsWith("team:")) return "Team";
  const name = principal.split(/:(.*)/s)[1] ?? "";
  return name.startsWith("@") || name.includes("*") ? "Rule" : "Account";
}

function sayPrincipal(principal) {
  if (principal === "everyone") return "Everyone who may sign in";
  if (principal.startsWith("team:")) return `Team ${principal.slice(5)}`;
  return principal;
}


// =============================================================================
// Drawing
// =============================================================================

// The name a person, team or rule is shown by: an account by its real name when an instance
// administrator is looking (the accounts are theirs to see), else its username.
function displayName(principal) {
  const kind = kindOf(principal);
  if (kind === "Account") {
    const username = principal.slice(principal.indexOf(":") + 1);
    return (principal.startsWith("local:") ? accounts?.accounts.find((item) => item.username === username)?.name : "") || username;
  }
  if (kind === "Rule") return ruleMeaning(principal);
  return sayPrincipal(principal);
}

// Whether a principal is an instance administrator, as far as this page knows: only instance
// administrators are sent the accounts and the rules that make administrators.
function isInstanceAdmin(principal) {
  if (!accounts) return false;
  if (accounts.rules?.admins?.includes(principal)) return true;
  return principal.startsWith("local:") && Boolean(accounts.accounts.find((item) => item.username === principal.slice(6))?.admin);
}

// One table row for each member rule, team and everyone, then one for each administrator rule
// that is not already one (they hold everything without any grant, so the grid has no cells).
function memberRows() {
  const teamsOf = (rule) => Object.entries(people.teams).filter(([, rules]) => rules.includes(rule)).map(([name]) => name);
  const rows = people.grid.map(({ principal, cells }) => ({
    principal, kind: kindOf(principal), cells, admin: isInstanceAdmin(principal),
    teams: principal.startsWith("team:") ? [] : teamsOf(principal),
    includes: principal.startsWith("team:") ? people.teams[principal.slice(5)] ?? [] : [],
  }));
  const known = new Set(rows.map((row) => row.principal));
  for (const rule of accounts?.rules?.admins ?? []) {
    if (!known.has(rule)) rows.push({ principal: rule, kind: kindOf(rule), cells: null, admin: true, teams: teamsOf(rule), includes: [] });
  }
  return rows;
}

// A person, team or rule: its name, and beneath it the raw identity (local:pat) as the files write it.
function whoCell(principal) {
  const cell = element("span", "who-cell");
  const raw  = element("span", "small muted mono", principal);
  cell.title = principal.startsWith("team:") ? `The team ${principal.slice(5)}` : ruleMeaning(principal);
  cell.append(element("span", "", displayName(principal)), raw);
  return cell;
}

const levelWord  = (level) => (level ? LEVEL_TEXT[level] : "No access");
const levelIndex = (level) => LEVELS.indexOf(level);

// The word for a row's level on the organization or on a project (``key``).
function levelOf(row, key) {
  if (!row.cells) return row.admin ? "everything" : null;
  return row.cells[key]?.level ?? null;
}

function levelText(row, key) {
  const level = levelOf(row, key);
  return level === "everything" ? (key === "organization" ? INSTANCE_ADMIN : "Everything") : levelWord(level);
}

// A level as the button that says why (the grants behind it), as the old grid's cells did; an
// instance administrator's row says so beside it.
function levelCell(row, column) {
  const cell = element("span", "level-cell");
  const found = row.cells?.[column.key];
  if (!found) {
    cell.append(element("span", "small", levelText(row, column.key)));
    return cell;
  }
  const button = element("button", `access-cell ${found.level ?? "none"}`, levelWord(found.level));
  button.type  = "button";
  button.setAttribute("aria-label", `${sayPrincipal(row.principal)} on ${column.name}: ${found.level ? LEVEL_TEXT[found.level] : "nothing"}`);
  button.addEventListener("click", () => {
    for (const other of page["grid-holder"].querySelectorAll(".access-cell[aria-pressed=true]")) other.setAttribute("aria-pressed", "false");
    button.setAttribute("aria-pressed", "true");
    explain(row.principal, column, found);
  });
  cell.append(button);
  if (row.admin && column.key === "organization") cell.append(element("span", "small muted", INSTANCE_ADMIN));
  return cell;
}

const chipsOf = (names, mono = false) => {
  const holder = element("div", "chips");
  holder.append(...names.map((name) => element("span", `chip${mono ? " mono" : ""}`, name)));
  return holder;
};

// The table of members: the organization's level, and each project's level as a column to add.
function buildMembers(rows) {
  const organizationColumn = { key: "organization", name: "The organization" };
  return dataTable(page["grid-holder"], rows, {
    id: "people-members", search: "Find people, teams or rules", sort: "who", noun: "member", rowKey: (row) => row.principal,
    columns: [
      { key: "who", label: "Person or rule", fixed: true, value: (row) => [displayName(row.principal), row.principal], render: (row) => whoCell(row.principal) },
      { key: "kind", label: "Kind", value: (row) => row.kind, className: "small" },
      { key: "teams", label: "Teams", value: (row) => row.teams, render: (row) => chipsOf(row.teams) },
      { key: "includes", label: "Includes", value: (row) => row.includes, render: (row) => chipsOf(row.includes, true) },
      { key: "level", label: "Highest level in the organization", value: (row) => levelText(row, "organization"),
        sortValue: (row) => (row.admin && !row.cells ? 99 : levelIndex(levelOf(row, "organization"))),
        render: (row) => levelCell(row, organizationColumn) },
    ],
    // Each project's level for each member, to add as columns.
    more: () => (people?.columns ?? []).filter((column) => column.key !== "organization").map((column) => ({
      key: `project:${column.key}`, label: column.name, value: (row) => levelText(row, column.key),
      sortValue: (row) => (row.admin && !row.cells ? 99 : levelIndex(levelOf(row, column.key))),
      render: (row) => levelCell(row, column),
    })),
    moreLabel: "Projects as columns",
    select: {},
    filters: [
      { key: "kind", label: "Kind", options: (found) => ["Account", "Team", "Everyone", "Rule"].filter((kind) => found.some((row) => row.kind === kind)).map((kind) => [kind, kind]),
        match: (row, value) => row.kind === value },
      { key: "level", label: "Level", all: "Every level",
        options: (found) => [...LEVELS.filter((level) => found.some((row) => levelOf(row, "organization") === level)).map((level) => [level, LEVEL_TEXT[level]]),
                             ...(found.some((row) => row.admin) ? [["instance", "Instance administrator"]] : []),
                             ...(found.some((row) => !levelOf(row, "organization")) ? [["none", "No access"]] : [])],
        match: (row, value) => (value === "instance" ? row.admin : (levelOf(row, "organization") ?? "none") === value) },
    ],
    empty: "No members yet. Members are the people, groups and rules let into this organization.",
    howTo: "organizations/people-and-teams", noMatch: "No member matches these filters.",
  });
}

// What a grant's target names: "all" is the organization, "project:Web" a project, "projects" every one.
function sayTarget(target) {
  if (target === "all") return "Everything in the organization";
  const [kind, name] = target.split(/:(.*)/s);
  if (name !== undefined) return `${kind[0].toUpperCase()}${kind.slice(1)} ${name}`;
  return `Every ${kind.replace(/s$/, "")}`;
}

// The grants as a table: who was given what level on what, and the file line that says so.
function buildGrants(rows) {
  const configAddress = (grant) => `config.html${inOrganization("", organization)}#${encodeURIComponent(grant.file)}`;
  return dataTable(page["grants-table"], rows, {
    id: "people-grants", search: "Find grants", sort: "to", noun: "grant", rowKey: (grant) => `${grant.file}:${grant.line}:${grant.to}:${grant.can}`,
    columns: [
      { key: "to", label: "To", fixed: true, value: (grant) => [displayName(grant.to), grant.to], render: (grant) => whoCell(grant.to) },
      { key: "can", label: "Can", value: (grant) => LEVEL_TEXT[grant.can], sortValue: (grant) => levelIndex(grant.can) },
      { key: "on", label: "On", value: (grant) => grant.on.map(sayTarget), className: "small" },
      { key: "from", label: "From", value: (grant) => (grant.file ? `${grant.file}, line ${grant.line}` : ""), className: "small mono",
        render: (grant) => (grant.file ? Object.assign(element("a", "", `${grant.file}, line ${grant.line}`), { href: configAddress(grant), title: "Open the file" }) : "") },
    ],
    filters: [
      { key: "can", label: "Level", all: "Every level", options: (found) => LEVELS.filter((level) => found.some((grant) => grant.can === level)).map((level) => [level, LEVEL_TEXT[level]]),
        match: (grant, value) => grant.can === value },
      { key: "to", label: "To", all: "Everyone and everything", options: (found) => [...new Set(found.map((grant) => grant.to))].sort().map((to) => [to, displayName(to)]),
        match: (grant, value) => grant.to === value },
    ],
    select: {},
    empty: "No grants yet. A grant gives a person, group, team or everyone a level on the organization or something in it.",
    howTo: "organizations/people-and-teams", noMatch: "No grant matches these filters.",
  });
}

function drawPeople() {
  const teamCount = Object.keys(people.teams).length;
  setText(page.count, `${people.members.length} member rule${people.members.length === 1 ? "" : "s"}, ${plural(teamCount, "team")}`);
}

function drawGrid() {
  membersTable.draw(memberRows());
  grantsTable.draw(people.grants);
}

function explain(principal, column, found) {
  const who = sayPrincipal(principal);
  if (!found.level) {
    page.why.replaceChildren(element("p", "", `${who} has no access to ${column.name}: no grant covers it.`));
    return;
  }
  const list = element("ul", "access-reasons");
  for (const grant of found.grants) {
    const item = element("li");
    const via  = grant.to === principal ? "Directly" : grant.to === "everyone" ? "As everyone" : `Through ${sayPrincipal(grant.to)}`;
    const file = element("a", "mono small", `${grant.file}, line ${grant.line}`);
    file.href  = `config.html${inOrganization("", organization)}#${encodeURIComponent(grant.file)}`;
    item.append(`${via}: ${LEVEL_TEXT[grant.can]} on ${grant.on.join(", ")} · `, file);
    list.append(item);
  }
  page.why.replaceChildren(element("p", "", `${who} holds ${LEVEL_TEXT[found.level]} on ${column.name}, the highest of:`), list);
}


// =============================================================================
// Loading
// =============================================================================

function openForm() {
  page["grid-holder"].hidden = true;
  page["grants-part"].hidden = true;
  page.why.hidden = true;
  page["edit-people"].hidden = true;
  page["people-form"].hidden = false;
  openOrgForm(page["people-form"], organization, people, people.targets, async () => {
    page["people-form"].hidden = true;
    page["grid-holder"].hidden = false;
    page["grants-part"].hidden = false;
    page.why.hidden = false;
    await refresh();
  });
}

// For the organization's administrators: who is paused, each with a way to let them go on.
async function drawPaused() {
  const reply = await fetch(inOrganization("api/probes", organization));
  const found = reply.ok ? (await reply.json()).paused : [];
  page.paused.hidden = !found.length;
  page["paused-list"].replaceChildren(...found.map((item) => {
    const release = rowButton("Let them go on", `${item.person} may launch and change inventories again`);
    release.addEventListener("click", async () => {
      const result = await send("api/probes/release", { org: organization, person: item.person });
      if (result.ok) await drawPaused();
    });
    return actionRow({ label: item.person, actions: [release], body: [element("span", "home-run-name mono", item.person),
      element("span", "small muted", `${plural(item.probes, "matching value")} · since ${dateText(item.since)}`)] });
  }));
}

async function refresh() {
  drawPaused().catch(() => {});
  people = await fetchJson(inOrganization("api/people", organization));
  page["edit-people"].hidden = !people.can_edit;
  drawPeople();
  drawGrid();
  page.why.replaceChildren(element("p", "small muted", "Each level is the highest a grant gives, directly, through a team, or to everyone."));
}

// The tabs: this organization, and (for server administrators) every account.
function showTab() {
  const tab = location.hash === "#accounts" && accounts ? "accounts" : "organization";
  for (const link of page["people-tabs"].querySelectorAll("a")) link.setAttribute("aria-current", String(link.dataset.tab === tab));
  page["organization-view"].hidden = tab !== "organization";
  page["accounts-view"].hidden = tab !== "accounts";
  if (tab === "accounts") drawAccounts(page.accounts).catch(() => setText(page.accounts, "Accounts could not be read."));
}

async function start() {
  drawNavbar("people");
  startPanels("people");
  drawBackdrops();
  const [{ organizations }, session] = await Promise.all([readOrganizations(), readSession()]);
  organization = chosenOrganization(organizations);
  accounts = session.admin ? await fetchJson("api/accounts").catch(() => null) : null;
  page["people-tabs"].hidden = !accounts;
  membersTable = buildMembers(null);
  grantsTable  = buildGrants(null);
  page["edit-people"].addEventListener("click", openForm);
  addEventListener("hashchange", showTab);
  showTab();
  await refresh();
}

start().catch((error) => setText(page.count, `People could not be read: ${error.message}`));
