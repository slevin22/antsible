// The People page: an organization's members and teams, and a grid of who can do what (each
// person rule and team against the organization and each project) where a cell says why.

// =============================================================================
// Imports
// =============================================================================

import { drawAccounts }                                      from "./accounts.js";
import { actionRow, rowButton }                              from "./actionrow.js";
import { drawBackdrops }                                     from "./backdrop.js";
import { element, setText, pageParts, emptyState }                       from "./dom.js";
import { drawNavbar }                                        from "./navbar.js";
import { openOrgForm }                                       from "./orgform.js";
import { chosenOrganization, inOrganization, readOrganizations } from "./orgs.js";
import { startPanels }                                       from "./panels.js";
import { fetchJson, readSession, send }                      from "./session.js";
import { plural }                                            from "./format.js";


// =============================================================================
// Constants
// =============================================================================

const page = pageParts(["paused", "paused-list", "count", "members", "teams", "edit-people", "grid-holder", "why", "people-form",
                        "people-tabs", "organization-view", "accounts-view", "accounts"]);

const LEVEL_TEXT = { view: "View", use: "Use", run: "Run", edit: "Edit", admin: "Admin" };

let organization = "";
let people       = null;
// Server administrators also get every account, to mark members and open the Accounts tab.
let accounts     = null;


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

function sayPrincipal(principal) {
  if (principal === "everyone") return "Everyone who may sign in";
  if (principal.startsWith("team:")) return `Team ${principal.slice(5)}`;
  return principal;
}


// =============================================================================
// Drawing
// =============================================================================

// A member rule; for server administrators, a local account's links to its row in Accounts,
// marked when it cannot sign in yet or must choose a new password.
function memberChip(rule) {
  if (!accounts || !rule.startsWith("local:") || rule.includes("*") || rule.includes("@")) return Object.assign(element("span", "chip mono", rule), { title: ruleMeaning(rule) });
  const username = rule.slice(6);
  const account  = accounts.accounts.find((item) => item.username === username);
  const chip  = element("a", "chip mono", rule);
  chip.href   = "#accounts";
  const marks = !account ? ["no account yet"] : [account.disabled ? "switched off" : "",
    account.must_change ? "must change password" : "", account.has_password ? "" : "no password yet"].filter(Boolean);
  chip.title = marks.length ? `${rule}: ${marks.join(", ")}` : `Open ${username}'s account`;
  if (marks.length) chip.append(element("span", "chip-note", ` · ${marks[0]}`));
  return chip;
}

function drawPeople() {
  const teamCount = Object.keys(people.teams).length;
  setText(page.count, `${people.members.length} member rule${people.members.length === 1 ? "" : "s"}, ${plural(teamCount, "team")}`);
  page.members.replaceChildren(...(people.members.length ? people.members.map(memberChip)
    : [emptyState("No members yet.", "organizations/people-and-teams")]));
  page.teams.replaceChildren(...(teamCount ? Object.entries(people.teams).map(([name, rules]) => {
    const block = element("div", "people-team");
    const list  = element("div", "chips");
    list.append(...rules.map((rule) => Object.assign(element("span", "chip mono", rule), { title: ruleMeaning(rule) })));
    block.append(element("span", "home-run-name", name), list);
    return block;
  }) : [emptyState("No teams yet.", "organizations/people-and-teams")]));
}

function drawGrid() {
  const table = element("table", "access-grid");
  const head  = element("tr");
  head.append(element("th", "", ""), ...people.columns.map((column) => {
    const cell = element("th");
    if (column.key === "organization") cell.textContent = column.name;
    else {
      const link = element("a", "", column.name);
      link.href  = `projects.html${inOrganization("", organization)}#${encodeURIComponent(column.key)}`;
      cell.append(link);
    }
    return cell;
  }));
  const body = element("tbody");
  for (const row of people.grid) {
    const line = element("tr");
    line.append(element("th", "mono", sayPrincipal(row.principal)));
    for (const column of people.columns) {
      const found  = row.cells[column.key];
      const cell   = element("td");
      const button = element("button", `access-cell ${found.level ?? "none"}`, found.level ? LEVEL_TEXT[found.level] : "—");
      button.type  = "button";
      button.setAttribute("aria-label", `${sayPrincipal(row.principal)} on ${column.name}: ${found.level ? LEVEL_TEXT[found.level] : "nothing"}`);
      button.addEventListener("click", () => {
        for (const other of table.querySelectorAll(".access-cell[aria-pressed=true]")) other.setAttribute("aria-pressed", "false");
        button.setAttribute("aria-pressed", "true");
        explain(row.principal, column, found);
      });
      cell.append(button);
      line.append(cell);
    }
    body.append(line);
  }
  const thead = element("thead");
  thead.append(head);
  table.append(thead, body);
  page["grid-holder"].replaceChildren(table);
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
  page.why.hidden = true;
  page["edit-people"].hidden = true;
  page["people-form"].hidden = false;
  openOrgForm(page["people-form"], organization, people, people.targets, async () => {
    page["people-form"].hidden = true;
    page["grid-holder"].hidden = false;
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
      element("span", "small muted", `${plural(item.probes, "matching value")} · since ${new Date(item.since * 1000).toLocaleString()}`)] });
  }));
}

async function refresh() {
  drawPaused().catch(() => {});
  people = await fetchJson(inOrganization("api/people", organization));
  page["edit-people"].hidden = !people.can_edit;
  drawPeople();
  drawGrid();
  page.why.replaceChildren(element("p", "small muted", "Each cell is the highest level a grant gives, directly, through a team, or to everyone."));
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
  page["edit-people"].addEventListener("click", openForm);
  addEventListener("hashchange", showTab);
  showTab();
  await refresh();
}

start().catch((error) => setText(page.count, `People could not be read: ${error.message}`));
