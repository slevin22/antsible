// The Schedules page: every schedule with its rule in plain words and next time, an agenda of
// the next seven days so clashes show, and one schedule's details with pause and edit.

// =============================================================================
// Imports
// =============================================================================

import { drawBackdrops }                                     from "./backdrop.js";
import { element, setText }                                  from "./dom.js";
import { drawNavbar }                                        from "./navbar.js";
import { chosenOrganization, inOrganization, readOrganizations } from "./orgs.js";
import { startPanels }                                       from "./panels.js";
import { openScheduleForm }                                  from "./scheduleform.js";
import { goToLogin, send }                                   from "./session.js";
import { statusShape, workflowShape }                        from "./shapes.js";


// =============================================================================
// Constants
// =============================================================================

const page = Object.fromEntries(
  ["count", "schedules", "new-schedule", "agenda", "schedule-name", "schedule-project", "pause",
   "edit-schedule", "schedule-problem", "schedule-detail", "schedule-form"]
    .map((id) => [id, document.getElementById(id)]));

const REFRESH_MS = 30000;
const DAY_MS     = 24 * 60 * 60 * 1000;
const RUNNING    = { skip: "Skips a time while its last run is still going",
                     queue: "Queues another run behind one still going",
                     "run anyway": "Runs even while its last run is still going" };

let organization = "";
let schedules    = [];
let targets      = [];


// =============================================================================
// Helpers
// =============================================================================

async function fetchJson(path) {
  const response = await fetch(path);
  if (response.status === 401) goToLogin(`schedules.html${location.search}`);
  if (!response.ok) throw new Error(String(response.status));
  return response.json();
}

const keyOf  = (item) => `${item.project}/${item.slug}`;
const chosen = () => schedules.find((item) => keyOf(item) === decodeURIComponent(location.hash.slice(1))) ?? null;

function when(iso) {
  return new Date(iso).toLocaleString([], { weekday: "short", day: "numeric", month: "short",
                                            hour: "2-digit", minute: "2-digit" });
}

function link(text, address) {
  const node = element("a", "", text);
  node.href  = address;
  return node;
}

function targetAddress(item) {
  const found = targets.find((target) => target.kind === item.kind && target.project === item.project
    && (target.slug === item.target || target.name === item.target));
  if (!found) return null;
  return `launch.html${inOrganization("", organization)}#${item.kind === "workflow" ? "w:" : ""}${encodeURIComponent(found.project)}/${encodeURIComponent(found.slug)}`;
}

// One colour per schedule in the agenda, from the scheme's own colours.
const HUES = ["var(--brand)", "var(--live)", "var(--ignored)", "var(--ok)", "var(--changed, var(--live))"];


// =============================================================================
// Drawing
// =============================================================================

function scheduleRow(item) {
  const row  = element("a", "home-run file-row");
  row.href   = `#${encodeURIComponent(keyOf(item))}`;
  row.dataset.key = keyOf(item);
  const text = element("span", "home-run-text");
  text.append(element("span", "home-run-name", item.name),
              element("span", "small muted", item.paused ? `Paused · ${item.words}` : item.words));
  const next = item.paused || !item.next.length ? "" : when(item.next[0]);
  row.append(item.paused ? statusShape("skipped") : item.kind === "workflow" ? workflowShape() : statusShape("ok"),
             text, element("span", "small muted", next));
  return row;
}

function drawList() {
  setText(page.count, `${schedules.length} schedule${schedules.length === 1 ? "" : "s"}`);
  const byProject = new Map();
  for (const item of schedules) (byProject.get(item.project_name) ?? byProject.set(item.project_name, []).get(item.project_name)).push(item);
  page.schedules.replaceChildren(...(schedules.length ? [...byProject].flatMap(([name, items]) => [
    element("h2", "section-title", name), ...items.map(scheduleRow)])
    : [element("p", "empty", "No schedules yet. Each lives in projects/<name>/schedules/.")]));
  const picked = chosen();
  for (const row of page.schedules.querySelectorAll("[data-key]")) {
    row.setAttribute("aria-current", String(Boolean(picked) && row.dataset.key === keyOf(picked)));
  }
}

// The next seven days, one row each, with a mark for every run at its time of day.
function drawAgenda() {
  const start = new Date();
  start.setHours(0, 0, 0, 0);
  const rows = [];
  for (let day = 0; day < 7; day += 1) {
    const from = start.getTime() + day * DAY_MS;
    const row  = element("div", "agenda-day");
    const name = new Date(from).toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" });
    const bar  = element("div", "agenda-bar");
    schedules.forEach((item, index) => {
      if (item.paused) return;
      for (const iso of item.week) {
        const at = new Date(iso).getTime();
        if (at < from || at >= from + DAY_MS) continue;
        const mark = element("a", "agenda-mark");
        mark.href  = `#${encodeURIComponent(keyOf(item))}`;
        mark.style.left = `${((at - from) / DAY_MS) * 100}%`;
        mark.style.background = HUES[index % HUES.length];
        mark.title = `${item.name} · ${when(iso)}`;
        mark.setAttribute("aria-label", mark.title);
        bar.append(mark);
      }
    });
    row.append(element("span", "small muted agenda-name", name), bar);
    rows.push(row);
  }
  const hours = element("div", "agenda-day agenda-hours");
  const scale = element("div", "agenda-bar");
  for (const hour of [0, 6, 12, 18]) {
    const tick = element("span", "small muted agenda-tick", `${String(hour).padStart(2, "0")}:00`);
    tick.style.left = `${(hour / 24) * 100}%`;
    scale.append(tick);
  }
  hours.append(element("span"), scale);
  const legend = element("div", "agenda-legend");
  schedules.forEach((item, index) => {
    if (item.paused || !item.week.length) return;
    const key = element("a", "small agenda-key");
    key.href  = `#${encodeURIComponent(keyOf(item))}`;
    const swatch = element("span", "agenda-swatch");
    swatch.style.background = HUES[index % HUES.length];
    key.append(swatch, item.name);
    legend.append(key);
  });
  page.agenda.replaceChildren(hours, ...rows, legend);
}

function drawDetail() {
  const item = chosen();
  page["schedule-form"].hidden = true;
  page["schedule-detail"].hidden = false;
  page["schedule-problem"].hidden = true;
  page.pause.hidden = !item?.can_edit;
  page["edit-schedule"].hidden = !item?.can_edit;
  drawList();
  if (!item) {
    setText(page["schedule-name"], schedules.length ? "Choose a schedule" : "No schedules yet");
    page["schedule-project"].replaceChildren();
    page["schedule-detail"].replaceChildren();
    return;
  }
  setText(page["schedule-name"], item.name);
  page["schedule-project"].replaceChildren("in ", link(item.project_name, `projects.html${inOrganization("", organization)}#${encodeURIComponent(item.project)}`));
  setText(page.pause, item.paused ? "Resume" : "Pause");
  const facts = element("dl", "facts");
  const add = (term, value) => {
    if (!value) return;
    const holder = element("dd");
    holder.append(value);
    facts.append(element("dt", "", term), holder);
  };
  const address = targetAddress(item);
  add("Runs", address ? link(item.target, address) : item.target);
  add("When", item.paused ? `${item.words}, paused` : item.words);
  add("Overlap", RUNNING[item.if_running]);
  add("Limit", item.values.limit);
  for (const [name, value] of Object.entries(item.answers)) add(name, String(value));
  if (item.last_time) {
    const last = item.last_run
      ? link(`${when(item.last_time)} · ${item.last_result}`,
             `${item.last_kind === "workflow" ? "workflow" : "run"}.html${inOrganization("", organization)}#${encodeURIComponent(item.last_run)}`)
      : `${when(item.last_time)} · ${item.last_result}`;
    add("Last time", last);
  }
  const next = element("ul", "rule-times");
  next.append(...item.next.map((iso) => element("li", "chip", when(iso))));
  page["schedule-detail"].replaceChildren(
    element("p", "small muted", item.description), facts,
    element("h3", "section-title", `${item.paused ? "Would run next" : "Runs next"} (your time)`), next);
}


// =============================================================================
// Actions
// =============================================================================

async function togglePause() {
  const item = chosen();
  page.pause.disabled = true;
  const reply = await send("api/schedules/pause", { org: organization, project: item.project,
                                                    schedule: item.slug, paused: !item.paused });
  page.pause.disabled = false;
  if (!reply.ok) {
    page["schedule-problem"].hidden = false;
    setText(page["schedule-problem"], reply.body.error ?? `The server said ${reply.status}.`);
    return;
  }
  await refresh();
}

function openForm(item) {
  page["schedule-detail"].hidden = true;
  page.pause.hidden = true;
  page["edit-schedule"].hidden = true;
  page["schedule-form"].hidden = false;
  if (!item) {
    setText(page["schedule-name"], "New schedule");
    page["schedule-project"].replaceChildren();
  }
  const projects = [...new Map(targets.map((target) => [target.project, { slug: target.project, name: target.project_name }])).values()];
  openScheduleForm(page["schedule-form"], organization, item, targets, projects, async (saved, draft) => {
    if (saved && !item && draft?.slug) history.replaceState(history.state, "", `#${encodeURIComponent(`${draft.project}/${draft.slug}`)}`);
    await refresh();
  });
}


// =============================================================================
// Loading
// =============================================================================

async function refresh() {
  schedules = await fetchJson(inOrganization("api/schedules", organization));
  if (!location.hash && schedules.length) history.replaceState(history.state, "", `#${encodeURIComponent(keyOf(schedules[0]))}`);
  drawAgenda();
  drawDetail();
}

async function start() {
  drawNavbar("schedules");
  startPanels("schedules");
  drawBackdrops();
  organization = chosenOrganization((await readOrganizations()).organizations);
  const [found, workflows] = await Promise.all([
    fetchJson(inOrganization("api/templates", organization)),
    fetchJson(inOrganization("api/workflows", organization)).catch(() => []),
  ]);
  targets = [...found.map((item) => ({ ...item, kind: "template" })), ...workflows];
  page.pause.addEventListener("click", togglePause);
  page["edit-schedule"].addEventListener("click", () => openForm(chosen()));
  page["new-schedule"].addEventListener("click", () => openForm(null));
  addEventListener("hashchange", drawDetail);
  await refresh();
  // Kept current, but never while a schedule is being edited.
  setInterval(() => {
    if (page["schedule-form"].hidden) refresh().catch(() => {});
  }, REFRESH_MS);
}

start().catch((error) => setText(page.count, `Schedules could not be read: ${error.message}`));
