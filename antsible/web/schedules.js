// The Schedules page: every schedule with its rule in plain words and next time, an agenda of
// the next seven days so clashes show, and one schedule's details with pause and edit.

// =============================================================================
// Imports
// =============================================================================

import { drawBackdrops }                                     from "./backdrop.js";
import { element, setText, pageParts, linkTo, addFact, sayProblem, emptyState }      from "./dom.js";
import { listRow, markCurrent }                              from "./listrow.js";
import { drawTree, treeOf }                                  from "./tree.js";
import { drawNavbar }                                        from "./navbar.js";
import { chosenOrganization, inOrganization, readOrganizations, readWritable } from "./orgs.js";
import { startPanels }                                       from "./panels.js";
import { openScheduleForm }                                  from "./scheduleform.js";
import { reviewRemoval }                                     from "./removal.js";
import { fetchJson, send }                                   from "./session.js";
import { statusShape, workflowShape }                        from "./shapes.js";
import { plural, dateText }                                  from "./format.js";
import { popup }                                             from "./popup.js";


// =============================================================================
// Constants
// =============================================================================

const page = pageParts(["count", "schedules", "new-schedule", "agenda", "schedule-name", "schedule-project", "pause",
   "edit-schedule", "delete-schedule", "schedule-problem", "schedule-detail", "schedule-form"]);

const REFRESH_MS = 30000;
const DAY_MS     = 24 * 60 * 60 * 1000;
const RUNNING    = { skip: "Skips a time while its last run is still going",
                     queue: "Queues another run behind one still going",
                     "run anyway": "Runs even while its last run is still going" };

// What this person may write (orgs.js, readWritable).
let writable = { organization: false, projects: [] };
let organization = "";
let schedules    = [];
let targets      = [];


// =============================================================================
// Helpers
// =============================================================================

const keyOf  = (item) => `${item.project}/${item.slug}`;
const chosen = () => schedules.find((item) => keyOf(item) === decodeURIComponent(location.hash.slice(1))) ?? null;

const when = (iso) => dateText(iso, "day");
const link = linkTo;

function targetAddress(item) {
  if (item.kind === "read") return `inventory.html${inOrganization("", organization)}#${encodeURIComponent(`i:${item.target}`)}`;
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

// Time zones such as America/New_York may break after their slash, never inside a word.
const breakable = (text) => text.replace(/\//g, "/\u200b");

function scheduleRow(item) {
  const next = item.paused || !item.next.length ? "" : when(item.next[0]);
  return listRow({ href: `#${encodeURIComponent(keyOf(item))}`, data: { key: keyOf(item) }, name: item.name,
                   detail: breakable(item.paused ? `Paused · ${item.words}` : item.words), end: next,
                   mark: item.paused ? statusShape("skipped") : item.kind === "workflow" ? workflowShape() : statusShape("ok"),
                   title: item.paused ? `${item.name} is paused` : `${item.name}: ${item.words}` });
}

function drawList() {
  setText(page.count, `${plural(schedules.length, "schedule")}`);
  // Schedules by project, as folders that fold.
  page.schedules.replaceChildren(...(schedules.length
    ? drawTree(treeOf(schedules, (item) => [item.project_name]), scheduleRow, { storage: "antsible-schedules-closed" })
    : [emptyState("No schedules yet. A schedule runs a template or workflow, or reads an inventory, by itself. Make one with New schedule.", "schedules")]));
  const picked = chosen();
  markCurrent(page.schedules, "key", picked ? keyOf(picked) : null);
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
  closeForm();
  page["schedule-detail"].hidden = false;
  page["schedule-problem"].hidden = true;
  page.pause.hidden = !item?.can_edit;
  page["edit-schedule"].hidden = page["delete-schedule"].hidden = !item?.can_edit;
  drawList();
  if (!item) {
    setText(page["schedule-name"], schedules.length ? "Choose a schedule" : "No schedules yet");
    page["schedule-project"].replaceChildren();
    page["schedule-detail"].replaceChildren();
    return;
  }
  setText(page["schedule-name"], item.name);
  page["schedule-project"].replaceChildren(...(item.project
    ? ["in ", link(item.project_name, `projects.html${inOrganization("", organization)}#${encodeURIComponent(item.project)}`)]
    : ["the organization's"]));
  setText(page.pause, item.paused ? "Resume" : "Pause");
  const facts = element("dl", "facts");
  const add = (term, value) => addFact(facts, term, value);
  const address = targetAddress(item);
  const shownTarget = targets.find((target) => target.kind === item.kind && target.slug === item.target)?.name ?? item.target;
  add(item.kind === "read" ? "Reads" : "Runs", address ? link(shownTarget, address) : shownTarget);
  if (item.kind === "read") add("Sources", item.source || "All of them");
  add("When", item.paused ? `${item.words}, paused` : item.words);
  if (item.kind !== "read") add("Overlap", RUNNING[item.if_running]);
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
  next.append(...item.next.map((iso) => Object.assign(element("li", "chip", when(iso)), { title: "A time it will run next" })));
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
    sayProblem(page["schedule-problem"], reply.body, `The server said ${reply.status}.`);
    return;
  }
  await refresh();
}

// Forms open in a pop-up over the page, so the schedule and the list stay in view beneath.
let formBox   = null;
let formTitle = null;
// Closed by the page itself (a redraw after saving), not by the person: nothing to refresh.
let quietClose = false;

function closeForm() {
  if (formBox?.isOpen()) {
    quietClose = true;
    formBox.close();
  }
  page["schedule-form"].hidden = true;
  page["schedule-form"].replaceChildren();
}

function openBox(title) {
  setText(formTitle, title);
  page["schedule-form"].hidden = false;
  formBox.open();
}

// Deleting a schedule removes its file; its runs so far stay on the Runs page.
function openRemoval(item) {
  openBox(`Delete ${item.name}`);
  reviewRemoval(page["schedule-form"], organization, {
    what: `the schedule ${item.name}`, file: item.file, note: "The runs it started stay on the Runs page. ",
    back: drawDetail,
    done: async () => {
      history.replaceState(history.state, "", location.pathname + location.search);
      await refresh();
    },
  });
}

function openForm(item, start = {}) {
  openBox(item ? `Edit ${item.name}` : "New schedule");
  // A new schedule may go only where this person may save it; a saved one stays where it is.
  const offered  = item ? targets : targets.filter(canSchedule);
  const projects = [...new Map(offered.filter((target) => target.project)
    .map((target) => [target.project, { slug: target.project, name: target.project_name }])).values()];
  const kind     = offered.some((target) => target.kind === "template") ? {}
    : { kind: offered.find((target) => target.kind !== "read")?.kind ?? "read" };
  openScheduleForm(page["schedule-form"], organization, item, offered, projects, async (saved, draft) => {
    if (saved && !item && draft?.slug) {
      history.replaceState(history.state, "", `#${encodeURIComponent(`${draft.kind === "read" ? "" : draft.project}/${draft.slug}`)}`);
    } else if (decodeURIComponent(location.hash).startsWith("#read:")) history.replaceState(history.state, "", location.pathname + location.search);
    await refresh();
  }, { ...kind, ...start });
}

// Whether this person may save a schedule of a target: an inventory read's is the
// organization's file, a template's or workflow's its project's.
function canSchedule(target) {
  return target.kind === "read" ? writable.organization : writable.projects.includes(target.project);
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
  const [found, workflows, inventories] = await Promise.all([
    fetchJson(inOrganization("api/templates", organization)),
    fetchJson(inOrganization("api/workflows", organization)).catch(() => []),
    fetchJson(inOrganization("api/inventories", organization)).catch(() => ({ inventories: [] })),
  ]);
  targets = [...found.map((item) => ({ ...item, kind: "template" })), ...workflows,
             ...inventories.inventories.map((item) => ({ kind: "read", project: "", slug: item.slug, name: item.name,
                                                         sources: (item.sources ?? []).map((source) => source.name) }))];
  // The pop-up the forms open in. Closed with its ×, Escape or a form's own Cancel; closing it
  // by hand drops a form half filled in, and the page is drawn again as it was.
  formTitle = element("h2", "", "");
  const holder = element("div", "popup-content");
  holder.append(formTitle, page["schedule-form"]);
  formBox = popup(holder, { label: "Schedule", closed: () => {
    page["schedule-form"].replaceChildren();
    // A form opened from an inventory's address leaves that address behind, as its Cancel does.
    if (decodeURIComponent(location.hash).startsWith("#read:")) history.replaceState(history.state, "", location.pathname + location.search);
    if (!quietClose) refresh().catch(() => {});
    quietClose = false;
  } });
  page.pause.addEventListener("click", togglePause);
  page["edit-schedule"].addEventListener("click", () => openForm(chosen()));
  page["delete-schedule"].addEventListener("click", () => openRemoval(chosen()));
  page["new-schedule"].addEventListener("click", () => openForm(null));
  writable = await readWritable(organization);
  // Only for those who may save a schedule of something: others would be refused at the end.
  page["new-schedule"].hidden = !targets.some(canSchedule);
  addEventListener("hashchange", drawDetail);
  // From an inventory's Schedule reads…: a new inventory read, filled in; "#read:<inventory>|<source>"
  // reads one source of it.
  const asked = decodeURIComponent(location.hash);
  const [reading, source = ""] = asked.startsWith("#read:") ? asked.slice(6).split("|") : [""];
  await refresh();
  if (reading) {
    const inventory = targets.find((target) => target.kind === "read" && target.slug === reading);
    const what = inventory ? `${inventory.name}${source ? ` ${source}` : ""}` : "";
    openForm(null, { kind: "read", project: "", target: reading, source, rule: "day at 05:00",
                     name: what ? `Read ${what}` : "", slug: `read_${reading}${source ? `_${source.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "")}` : ""}`.slice(0, 63) });
  }
  // Kept current, but never while a schedule is being edited.
  setInterval(() => {
    if (!formBox.isOpen()) refresh().catch(() => {});
  }, REFRESH_MS);
}

start().catch((error) => setText(page.count, `Schedules could not be read: ${error.message}`));
