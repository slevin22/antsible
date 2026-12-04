// The Home page: what is running, what needs looking at, what finished lately, and what comes
// next, in the organization being worked in. Each item links to its run.

// =============================================================================
// Imports
// =============================================================================

import { drawBackdrops }                                     from "./backdrop.js";
import { element, formatSeconds, setText, pageParts }        from "./dom.js";
import { ago, finishedOrder, historyDays, homeHeadline, outcomeOf, progressText } from "./homeview.js";
import { drawNavbar }                                        from "./navbar.js";
import { chosenOrganization, inOrganization, readOrganizations } from "./orgs.js";
import { fetchJson }                                         from "./session.js";
import { statusShape }                                       from "./shapes.js";
import { startPanels }                                       from "./panels.js";
import { plural }                                            from "./format.js";


// =============================================================================
// Constants
// =============================================================================

const LIVE_MS  = 2000;
const QUIET_MS = 10000;

const page = pageParts(["get-started", "get-started-steps", "history-part", "history", "organization", "headline", "freshness", "running", "needs", "finished", "all-runs"]);

let organization = "";


// =============================================================================
// Helpers
// =============================================================================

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
              element("span", "small muted", `${plural(problems, "problem")} in the config files`));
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
  drawHistory(home.history ?? [], now);
  if (home.running.length || home.finished.length) page["get-started"].hidden = true;
  else drawGetStarted();
}

// Until the organization has run something, Home lists the way there: where playbooks come
// from, which hosts, the template that joins them, a first run, and a schedule. Each step links
// to the page that does it and is ticked once done.
let started = false;

async function drawGetStarted() {
  if (started) return;
  started = true;
  const read = (path) => fetchJson(inOrganization(path, organization)).catch(() => null);
  const [projects, inventories, templates, schedules] = await Promise.all([
    read("api/projects"), read("api/inventories"), read("api/templates"), read("api/schedules")]);
  const steps = [
    ["Make a project: where the playbooks come from, a Git repository or a folder on the server.",
     "projects.html", projects?.length],
    ["Say which hosts to run on, in Inventory. Optional: a template can also use an inventory file from the project.",
     "inventory.html", inventories?.inventories?.length],
    ["Make a template: a playbook and its hosts, ready to run. On a project's playbook, Make a template does it in one click.",
     "launch.html", templates?.length],
    ["Run it from Launch, and watch it on its run page.", "launch.html", false],
    ["Optional: run it on a schedule.", "schedules.html", schedules?.length],
  ];
  page["get-started-steps"].replaceChildren(...steps.map(([text, address, done]) => {
    const item = element("li", done ? "done" : "");
    const link = element("a", "", text);
    link.href  = inOrganization(address, organization);
    item.append(element("span", "get-started-mark", done ? "✓" : ""), link);
    if (done) item.title = "Done";
    return item;
  }));
  page["get-started"].hidden = false;
}

// Each project's last 14 days: a square per day, colored by how its runs went, that opens that
// day's runs on the Runs page.
function drawHistory(history, now) {
  page["history-part"].hidden = !history.length;
  page.history.replaceChildren(...history.map((project) => {
    const row = element("div", "history-row");
    const strip = element("div", "history-strip");
    strip.setAttribute("role", "list");
    strip.append(...historyDays(project.runs, now).map((day) => {
      const total = day.ok + day.failed + day.running;
      const went = !total ? "none" : day.failed ? "failed" : day.running ? "running" : "ok";
      const label = new Date(`${day.day}T12:00`).toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" });
      const said = total ? [day.ok && `${day.ok} went well`, day.failed && `${day.failed} failed`, day.running && `${day.running} running`]
        .filter(Boolean).join(", ") : "no runs";
      const cell = element(total ? "a" : "span", `history-day ${went}`);
      cell.setAttribute("role", "listitem");
      cell.title = `${project.name}, ${label}: ${said}`;
      cell.setAttribute("aria-label", cell.title);
      if (total) cell.href = `runs.html${inOrganization("", organization)}#project=${encodeURIComponent(project.project)}&day=${day.day}`;
      return cell;
    }));
    row.append(element("span", "small history-name", project.name), strip);
    return row;
  }));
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
