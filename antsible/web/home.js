// The Home page: what is running, what needs looking at, what finished lately, and what comes
// next, in the organization being worked in. Each item links to its run.

// =============================================================================
// Imports
// =============================================================================

import { drawBackdrops }                                     from "./backdrop.js";
import { element, formatSeconds, setText, pageParts, sayProblem } from "./dom.js";
import { ago, environmentTrouble, finishedOrder, historyDays, homeHeadline, outcomeOf, progressText } from "./homeview.js";
import { drawNavbar }                                        from "./navbar.js";
import { chosenOrganization, inOrganization, readOrganizations } from "./orgs.js";
import { fetchJson, send }                                   from "./session.js";
import { statusShape }                                       from "./shapes.js";
import { startPanels }                                       from "./panels.js";
import { plural }                                            from "./format.js";


// =============================================================================
// Constants
// =============================================================================

const LIVE_MS  = 2000;
const QUIET_MS = 10000;

const page = pageParts(["get-started", "get-started-steps", "history-part", "history", "organization", "headline", "freshness", "running", "needs", "finished", "all-runs", "version"]);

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

// A workflow run as a row like a playbook run's, linking to its page.
const WORKFLOW_SHAPE = { succeeded: "ok", failed: "failed", cancelled: "skipped", interrupted: "interrupted" };
const WORKFLOW_TEXT  = { running: "Running", waiting: "Waiting for an approval", succeeded: "Succeeded",
                         failed: "Failed", cancelled: "Cancelled", interrupted: "Interrupted" };

// A workflow run's times come as ISO text (playbook runs' as seconds): seconds since 1970, or
// null when there is none yet.
const secondsOf = (iso) => (iso ? Date.parse(iso) / 1000 : null);

function workflowRow(run, now) {
  const row  = element("a", "home-run");
  row.href   = `workflow.html${inOrganization("", organization)}#${encodeURIComponent(run.id)}`;
  const live = run.state === "running" || run.state.startsWith("waiting");
  const mark = live ? element("span", "home-ant walking") : statusShape(WORKFLOW_SHAPE[run.state] ?? "skipped");
  if (live) mark.append(element("span", "ant"));
  const text = element("span", "home-run-text");
  text.append(element("span", "home-run-name", `${run.workflow} · ${run.project_name}`),
              element("span", "small muted", `Workflow · ${WORKFLOW_TEXT[run.state] ?? run.state}`));
  const started = secondsOf(run.started) ?? now;
  const when = live ? formatSeconds(now - started) : ago(now - (secondsOf(run.ended) ?? started));
  row.append(mark, text, element("span", "small muted home-run-when", when));
  return row;
}

// An approval waiting for the person, answered here: a reason if they want one, then Approve or
// Deny. Approvals the person may not answer are on the Approvals page, not in "Needs you".
function approvalRow(item, now) {
  const row  = element("div", "home-run home-approval");
  const text = element("span", "home-run-text");
  const link = element("a", "home-run-name", `${item.workflow} · ${item.step}`);
  link.href  = `workflow.html${inOrganization("", organization)}#${encodeURIComponent(item.run)}`;
  text.append(link, element("span", "small muted", item.message || `${item.step} needs approval.`));
  const reason = element("input", "field");
  reason.placeholder = "Why (optional)";
  reason.setAttribute("aria-label", `Reason for ${item.workflow}, ${item.step}`);
  const yes = element("button", "button-primary", "Approve");
  const no  = element("button", "button", "Deny");
  const said = element("span", "small failed");
  for (const [button, approve] of [[yes, true], [no, false]]) {
    button.type = "button";
    button.addEventListener("click", async () => {
      yes.disabled = no.disabled = true;
      const result = await send("api/approvals/decide", { org: organization, run: item.run, step: item.step,
                                                           approve, reason: reason.value.trim() });
      if (!result.ok) {
        sayProblem(said, result.body);
        yes.disabled = no.disabled = false;
        return;
      }
      refreshSoon();
    });
  }
  const answer = element("span", "home-answer");
  answer.append(reason, yes, no, said);
  text.append(answer);
  row.append(statusShape("waiting"), text, element("span", "small muted home-run-when", ago(now - (item.asked_at ?? now))));
  return row;
}

function environmentRow(item) {
  const row  = element("a", "home-run");
  row.href   = `environments.html${inOrganization("", organization)}#${encodeURIComponent(`environments/${item.slug}`)}`;
  const text = element("span", "home-run-text");
  text.append(element("span", "home-run-name", `Environment ${item.name}`), element("span", "small muted", item.text));
  row.append(statusShape("failed"), text, element("span"));
  return row;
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

// What Home shows besides api/home: waiting approvals and workflow runs, each read alongside.
let approvals    = [];
let drawnNeeds   = "";
let environmentNotes = [];
let workflowRuns = [];
// A row being typed in (an approval's reason) is not drawn over by the next refresh.
const typing = () => Boolean(document.activeElement?.matches?.(".home-approval input"));

function draw(home) {
  const now = home.now;
  // Approvals for this person and live workflows count as things to look at and things going.
  const forMe   = approvals.filter((item) => item.can_answer).length;
  const flowing = workflowRuns.filter((run) => run.state === "running" || run.state.startsWith("waiting")).length;
  setText(page.headline, homeHeadline({ ...home, running: [...home.running, ...Array(flowing).fill(null)],
                                        needs_you: [...home.needs_you, ...Array(forMe + environmentNotes.length).fill(null)] }));
  setText(page.freshness, `Updated ${new Date(now * 1000).toLocaleTimeString()}`);
  if (home.version) setText(page.version, `Antsible ${home.version}`);

  const liveFlows = workflowRuns.filter((run) => run.state === "running" || run.state.startsWith("waiting"));
  const doneFlows = workflowRuns.filter((run) => !liveFlows.includes(run) && run.ended).slice(0, SHOWN_FLOWS);
  fill(page.running, [...liveFlows.map((run) => workflowRow(run, now)), ...home.running.map((run) => runningRow(run, now))],
       home.finished.length ? `Nothing running. The last run ended ${ago(now - (home.finished[0].ended ?? now))}.`
                            : "Nothing running.");
  // What needs this person: approvals they may answer first, then the config and runs in trouble.
  const mine  = approvals.filter((item) => item.can_answer);
  const needs = [...mine.map((item) => approvalRow(item, now)), ...home.needs_you.map((run) => finishedRow(run, now))];
  if (home.config_problems) needs.unshift(configRow(home.config_problems));
  needs.push(...environmentNotes.map(environmentRow));
  // Redrawn only when what it lists changes: a row that is rebuilt under the pointer would lose
  // the click on its Approve, and one being typed in would lose its reason.
  const needsKey = JSON.stringify([mine.map((item) => [item.run, item.step]), home.needs_you.map((run) => [run.id, run.outcome]),
                                   home.config_problems, environmentNotes]);
  if (needsKey !== drawnNeeds && !typing()) {
    drawnNeeds = needsKey;
    fill(page.needs, needs, "Nothing needs you.");
  }
  // Playbook runs and workflow runs together, newest first by when they ended.
  const finished = [...finishedOrder(home.finished).map((run) => [run.ended ?? run.started, finishedRow(run, now)]),
                    ...doneFlows.map((run) => [secondsOf(run.ended), workflowRow(run, now)])]
    .sort(([a], [b]) => b - a).map(([, row]) => row);
  fill(page.finished, finished, "No finished runs yet.");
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

// Read again soon after an approval is answered, so its row goes and the workflow moves on.
function refreshSoon() {
  clearTimeout(nextRefresh);
  nextRefresh = setTimeout(refresh, 300);
}
let nextRefresh = 0;

async function refresh() {
  clearTimeout(nextRefresh);
  let wait = QUIET_MS;
  try {
    const [home, waiting, flows, environments] = await Promise.all([
      fetchJson(inOrganization("api/home", organization)),
      fetchJson(inOrganization("api/approvals", organization)).then((reply) => reply.approvals ?? []).catch(() => []),
      fetchJson(inOrganization("api/workflow-runs", organization)).catch(() => []),
      fetchJson(inOrganization("api/environments", organization)).catch(() => null),
    ]);
    environmentNotes = environments ? environmentTrouble(environments.environments, environments.podman) : [];
    approvals    = waiting;
    workflowRuns = flows;
    draw(home);
    if (home.running.length || workflowRuns.some((run) => run.state === "running")) wait = LIVE_MS;
  } catch (error) {
    setText(page.freshness, `Cannot reach Antsible: ${error.message}. Trying again.`);
  }
  nextRefresh = setTimeout(refresh, wait);
}

// How many finished workflow runs Recently finished shows beside the playbook runs.
const SHOWN_FLOWS = 5;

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
