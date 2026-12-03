// The People page: an organization's members and teams, and a grid of who can do what (each
// person rule and team against the organization and each project) where a cell says why.

// =============================================================================
// Imports
// =============================================================================

import { drawBackdrops }                                     from "./backdrop.js";
import { element, setText }                                  from "./dom.js";
import { drawNavbar }                                        from "./navbar.js";
import { openOrgForm }                                       from "./orgform.js";
import { chosenOrganization, inOrganization, readOrganizations } from "./orgs.js";
import { startPanels }                                       from "./panels.js";
import { goToLogin }                                         from "./session.js";


// =============================================================================
// Constants
// =============================================================================

const page = Object.fromEntries(
  ["count", "members", "teams", "edit-people", "grid-holder", "why", "people-form"]
    .map((id) => [id, document.getElementById(id)]));

const LEVEL_TEXT = { view: "View", use: "Use", run: "Run", edit: "Edit", admin: "Admin" };

let organization = "";
let people       = null;


// =============================================================================
// Helpers
// =============================================================================

async function fetchJson(path) {
  const response = await fetch(path);
  if (response.status === 401) goToLogin(`people.html${location.search}`);
  if (!response.ok) throw new Error(String(response.status));
  return response.json();
}

function sayPrincipal(principal) {
  if (principal === "everyone") return "Everyone who may sign in";
  if (principal.startsWith("team:")) return `Team ${principal.slice(5)}`;
  return principal;
}


// =============================================================================
// Drawing
// =============================================================================

function drawPeople() {
  const teamCount = Object.keys(people.teams).length;
  setText(page.count, `${people.members.length} member rule${people.members.length === 1 ? "" : "s"}, ${teamCount} team${teamCount === 1 ? "" : "s"}`);
  page.members.replaceChildren(...(people.members.length ? people.members.map((rule) => element("span", "chip mono", rule))
    : [element("p", "empty", "No members yet.")]));
  page.teams.replaceChildren(...(teamCount ? Object.entries(people.teams).map(([name, rules]) => {
    const block = element("div", "people-team");
    const list  = element("div", "chips");
    list.append(...rules.map((rule) => element("span", "chip mono", rule)));
    block.append(element("span", "home-run-name", name), list);
    return block;
  }) : [element("p", "empty", "No teams yet.")]));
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

async function refresh() {
  people = await fetchJson(inOrganization("api/people", organization));
  page["edit-people"].hidden = !people.can_edit;
  drawPeople();
  drawGrid();
  page.why.replaceChildren(element("p", "small muted", "Each cell is the highest level a grant gives, directly, through a team, or to everyone."));
}

async function start() {
  drawNavbar("people");
  startPanels("people");
  drawBackdrops();
  organization = chosenOrganization((await readOrganizations()).organizations);
  page["edit-people"].addEventListener("click", openForm);
  await refresh();
}

start().catch((error) => setText(page.count, `People could not be read: ${error.message}`));
