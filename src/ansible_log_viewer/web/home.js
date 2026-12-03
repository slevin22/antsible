// The Home page: what is running, what needs looking at, what finished lately, and what comes
// next, in the organization being worked in. Each item links to its run.

// =============================================================================
// Imports
// =============================================================================

import { drawBackdrops }                                     from "./backdrop.js";
import { element, formatSeconds, setText }                   from "./dom.js";
import { ago, finishedOrder, homeHeadline, outcomeOf, progressText } from "./homeview.js";
import { drawNavbar }                                        from "./navbar.js";
import { chosenOrganization, inOrganization, readOrganizations } from "./orgs.js";
import { goToLogin }                                         from "./session.js";
import { statusShape }                                       from "./shapes.js";
import { startPanels }                                       from "./panels.js";


// =============================================================================
// Constants
// =============================================================================

const LIVE_MS  = 2000;
const QUIET_MS = 10000;

const page = Object.fromEntries(
  ["organization", "headline", "freshness", "running", "needs", "finished", "all-runs"]
    .map((id) => [id, document.getElementById(id)]));

let organization = "";


// =============================================================================
// Helpers
// =============================================================================

async function fetchJson(path) {
  const response = await fetch(path);
  if (response.status === 401) goToLogin();
  if (!response.ok) throw new Error(`${response.status} for ${path}`);
  return response.json();
}

function runAddress(run) {
  return `run.html${inOrganization("", organization)}#${encodeURIComponent(run.id)}`;
}

function title(run) {
  const project = run.project_name ?? run.project;
  return project ? `${run.playbook} · ${project}` : run.playbook;
}


// =============================================================================
// Drawing
// =============================================================================

// One row: a mark, the run's name and what it is doing or how it ended, and when.
function runRow(mark, run, detail, when) {
  const row  = element("a", "home-run");
  row.href   = runAddress(run);
  const text = element("span", "home-run-text");
  text.append(element("span", "home-run-name", title(run)), element("span", "small muted", detail));
  row.append(mark, text, element("span", "small muted home-run-when", when));
  return row;
}

function runningRow(run, now) {
  const ant = element("span", "home-ant walking");
  ant.append(element("span", "ant"));
  const doing = [run.task, progressText(run)].filter(Boolean).join(" · ");
  return runRow(ant, run, doing, formatSeconds(now - run.started));
}

function finishedRow(run, now) {
  const { status, text } = outcomeOf(run);
  return runRow(statusShape(status), run, text, ago(now - (run.ended ?? run.started)));
}

function configRow(problems) {
  const row = element("a", "home-run");
  row.href  = inOrganization("config.html", organization);
  const text = element("span", "home-run-text");
  text.append(element("span", "home-run-name", "Config"),
              element("span", "small muted", `${problems} problem${problems === 1 ? "" : "s"} in the config files`));
  row.append(statusShape("failed"), text, element("span"));
  return row;
}

function fill(list, rows, empty) {
  list.replaceChildren(...(rows.length ? rows : [element("p", "empty", empty)]));
}

function draw(home) {
  const now = home.now;
  setText(page.headline, homeHeadline(home));
  setText(page.freshness, `Updated ${new Date(now * 1000).toLocaleTimeString()}`);

  fill(page.running, home.running.map((run) => runningRow(run, now)),
       home.finished.length ? `Nothing running. The last run ended ${ago(now - (home.finished[0].ended ?? now))}.`
                            : "Nothing running.");
  const needs = home.needs_you.map((run) => finishedRow(run, now));
  if (home.config_problems) needs.unshift(configRow(home.config_problems));
  fill(page.needs, needs, "Nothing needs you.");
  fill(page.finished, finishedOrder(home.finished).map((run) => finishedRow(run, now)),
       "No finished runs yet.");
}


// =============================================================================
// Loading
// =============================================================================

async function refresh() {
  let wait = QUIET_MS;
  try {
    const home = await fetchJson(inOrganization("api/home", organization));
    draw(home);
    if (home.running.length) wait = LIVE_MS;
  } catch (error) {
    setText(page.freshness, `Cannot reach Antsible: ${error.message}. Trying again.`);
  }
  setTimeout(refresh, wait);
}

// The next scheduled runs, soonest first, each linking to its schedule.
const SHOWN_COMING = 8;
const COMING_MS    = 60000;

async function drawComing() {
  const holder = document.getElementById("coming");
  let schedules = [];
  try {
    schedules = await fetchJson(inOrganization("api/schedules", organization));
  } catch {
    holder.replaceChildren(element("p", "empty", "Schedules could not be read."));
    return;
  }
  const coming = schedules.filter((item) => !item.paused)
    .flatMap((item) => item.next.map((iso) => ({ item, at: new Date(iso) })))
    .sort((a, b) => a.at - b.at).slice(0, SHOWN_COMING);
  holder.replaceChildren(...(coming.length ? coming.map(({ item, at }) => {
    const row  = element("a", "home-run");
    row.href   = `schedules.html${inOrganization("", organization)}#${encodeURIComponent(`${item.project}/${item.slug}`)}`;
    const text = element("span", "home-run-text");
    text.append(element("span", "home-run-name", item.name),
                element("span", "small muted", `${item.project_name} · ${item.target}`));
    row.append(statusShape(null), text, element("span", "small muted",
      at.toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" })));
    return row;
  }) : [element("p", "empty", "Nothing scheduled.")]));
}

async function start() {
  drawNavbar("home");
  startPanels("home");
  drawBackdrops();
  const { organizations } = await readOrganizations();
  organization = chosenOrganization(organizations);
  const named = organizations.find((item) => item.slug === organization);
  setText(page.organization, named && organizations.length > 1 ? named.name : "");
  page["all-runs"].href = inOrganization("runs.html", organization);
  document.getElementById("all-schedules").href = inOrganization("schedules.html", organization);
  drawComing();
  setInterval(drawComing, COMING_MS);
  refresh();
}

start();
