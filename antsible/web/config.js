// The Config page: the config files a person may read in their organization, with their
// problems, and the organization's recent activity for its administrators. Files can be edited
// here; the editor checks each change before it is saved.

// =============================================================================
// Imports
// =============================================================================

import { groupFiles, shortName, withGuides, yamlParts }   from "./configview.js";
import { element, setText, pageParts }                    from "./dom.js";
import { showHistory }                                    from "./history.js";
import { drawInstance }                                   from "./instanceform.js";
import { listRow, markCurrent }                           from "./listrow.js";
import { drawNavbar }                                     from "./navbar.js";
import { chosenOrganization, inOrganization, readOrganizations } from "./orgs.js";
import { fetchJson }                                      from "./session.js";
import { statusShape }                                    from "./shapes.js";
import { startPanels }                                    from "./panels.js";
import { openEditor }                                     from "./editor.js";
import { plural, dateText }                               from "./format.js";
import { dataTable }                                        from "./datatable.js";


// =============================================================================
// Constants
// =============================================================================

const page = pageParts(["status", "files", "separation", "activity-section", "activity", "file-name", "file-kind",
   "file-problems", "file", "edit", "editor", "link-note", "instance-entry", "instance-form", "history-open", "history"]);

const NO_FILES = "No config files yet. Organizations are read from the antsible.d folder beside "
               + "Antsible's settings, usually ~/.config/antsible/antsible.d.";

let orgs         = null;
let organization = "";
let files        = [];
let shown        = null;


// =============================================================================
// Helpers
// =============================================================================

const when = (iso) => dateText(iso);


// =============================================================================
// Drawing
// =============================================================================

function fileButton(file) {
  const button = element("a", "file-row");
  button.href  = `#${encodeURIComponent(file.path)}`;
  button.dataset.path = file.path;
  const count  = file.problems.length;
  const note   = count ? plural(count, "problem") : file.kind === "not used yet" ? file.kind : "";
  button.append(statusShape(count ? "failed" : "ok"), element("span", "grow", shortName(file.path)),
                element("span", "small muted", note));
  return button;
}

function drawFiles(loadedAt) {
  const problems = files.reduce((sum, file) => sum + file.problems.length, 0);
  const troubled = files.filter((file) => file.problems.length).length;
  setText(page.status, files.length === 0 ? NO_FILES
    : `Loaded ${when(loadedAt)} · ${problems ? `${plural(problems, "problem")} in ${plural(troubled, "file")}` : "no problems"}`);
  page.files.replaceChildren(...groupFiles(files).map(({ name, files: members }) => {
    const group = element("section", "file-group");
    group.append(element("h2", "section-title", name), ...members.map(fileButton));
    return group;
  }));
}

function codeLine(number, text, problems) {
  const row = element("div", problems.length ? "code-line problem" : "code-line");
  const code = element("span", "code-text");
  code.append(...withGuides(yamlParts(text)).map(({ text: part, kind }) => element("span", `yaml-${kind}`, part)));
  row.append(element("span", "code-number", String(number)), code);
  const lines = [row];
  for (const problem of problems) {
    const note = element("div", "code-problem");
    note.append(statusShape("failed"), element("span", "", problem.message));
    lines.push(note);
  }
  return lines;
}

function drawFile(file) {
  shown = file;
  page.history.hidden = true;
  page["history-open"].hidden = !file;
  page.editor.hidden = true;
  page["file-problems"].hidden = false;
  page.file.hidden   = false;
  page.edit.hidden   = !file || file.cut || file.link;
  page["link-note"].hidden = !file?.link;
  setText(page["link-note"], file?.link ? "This file is a link to a shared piece; it is edited where it lives, so every place that uses it changes together." : "");
  for (const row of page.files.querySelectorAll(".file-row")) {
    row.setAttribute("aria-current", String(row.dataset.path === file?.path));
  }
  if (!file) {
    setText(page["file-name"], files.length ? "Choose a file" : "No file chosen");
    setText(page["file-kind"], "");
    setText(page["file-problems"], "");
    page.file.replaceChildren();
    return;
  }
  setText(page["file-name"], file.path);
  setText(page["file-kind"], file.kind);
  setText(page["file-problems"], file.problems.length ? plural(file.problems.length, "problem") : "No problems");
  page["file-problems"].className = file.problems.length ? "small failed" : "small muted";

  const byLine = new Map();
  for (const problem of file.problems) {
    if (!byLine.has(problem.line)) byLine.set(problem.line, []);
    byLine.get(problem.line).push(problem);
  }
  const lines = file.text.split("\n");
  if (lines.at(-1) === "") lines.pop();
  page.file.replaceChildren(...lines.flatMap((text, index) => codeLine(index + 1, text, byLine.get(index + 1) ?? [])));
  if (file.cut) page.file.append(element("p", "small muted", "The file is longer than Antsible reads; the rest is not shown."));
  page.file.querySelector(".problem")?.scrollIntoView({ block: "center" });
}

// Where an activity entry's thing has a page: a file here, a run, or a template or workflow.
function thingAddress(thing) {
  const [kind, ...rest] = thing.split(":");
  const name = rest.join(":");
  const place = inOrganization("", organization);
  if (kind === "file" && files.some((file) => file.path === name)) return `#${encodeURIComponent(name)}`;
  if (kind === "run") return `run.html${place}#${encodeURIComponent(name)}`;
  return null;
}

// The organization's activity in the table engine: who did what, to what, how it went.
function drawActivity(entries) {
  const select = (key, label) => ({ key, label, options: (rows) => [...new Set(rows.map((entry) => entry[key]).filter(Boolean))].sort()
    .map((value) => [value, value]), match: (entry, value) => entry[key] === value });
  dataTable(page.activity, entries, {
    id: "activity", search: "Find in the activity", noun: "entry", nouns: "entries", sort: "time", down: true,
    rowKey: (entry) => `${entry.time}-${entry.who}-${entry.action}-${entry.thing}`,
    columns: [
      { key: "time", label: "When", value: (entry) => entry.time, render: (entry) => element("span", "small muted", when(entry.time)), searched: false },
      { key: "who", label: "Who", value: (entry) => entry.who, className: "mono small" },
      { key: "action", label: "What", value: (entry) => entry.action, className: "small" },
      { key: "thing", label: "To", value: (entry) => entry.thing ?? "", render: (entry) => {
        const address = entry.thing ? thingAddress(entry.thing) : null;
        const thing = element(address ? "a" : "span", "small", entry.thing ?? "");
        if (address) thing.href = address;
        return thing;
      } },
      { key: "outcome", label: "Outcome", value: (entry) => entry.outcome ?? "", className: "small", shown: false },
      { key: "detail", label: "Detail", value: (entry) => entry.detail ?? "", className: "small muted" },
    ],
    filters: [select("who", "Person"), select("action", "Action"), select("outcome", "Outcome")],
    empty: "Nothing has happened here yet.", noMatch: "Nothing matches.",
  });
}


// =============================================================================
// Loading
// =============================================================================

// The instance (its name, the default organization, how long things are kept), as a form; its file
// is instance.yml, which the form saves through the same review.
async function showInstance() {
  for (const id of ["file", "editor", "edit", "file-problems", "link-note"]) page[id].hidden = true;
  setText(page["file-name"], "Instance");
  setText(page["file-kind"], "Its name, the default organization, and how long things are kept · instance.yml");
  page["instance-form"].hidden = false;
  markCurrent(page["instance-entry"], "instance", "instance");
  markCurrent(page.files, "path", null);
  await drawInstance(page["instance-form"], orgs);
}

async function showChosenFile() {
  const path = decodeURIComponent(location.hash.slice(1));
  page["instance-form"].hidden = true;
  markCurrent(page["instance-entry"], "instance", null);
  if (path === "instance" && orgs?.admin) {
    await showInstance();
    return;
  }
  page.file.hidden = false;
  if (!files.some((file) => file.path === path)) {
    drawFile(null);
    return;
  }
  drawFile(await fetchJson(inOrganization(`api/config/file?path=${encodeURIComponent(path)}`, organization)));
}

// The file's versions in place of its text; restoring one opens the editor with it.
function openHistory() {
  for (const id of ["file", "editor", "edit", "file-problems", "history-open"]) page[id].hidden = true;
  page.history.hidden = false;
  showHistory(page.history, organization, shown, {
    close: () => drawFile(shown),
    restore: (text) => {
      page.history.hidden = true;
      edit(text);
    },
  }).catch((error) => page.history.replaceChildren(element("p", "small failed", `The history could not be read: ${error.message}`)));
}

function edit(draft = null) {
  page.file.hidden   = true;
  page["file-problems"].hidden = true;
  page.edit.hidden   = true;
  page.editor.hidden = false;
  openEditor(page.editor, organization, shown, async (saved) => {
    if (saved) {
      const overview = await fetchJson(inOrganization("api/config", organization));
      files = overview.files;
      drawFiles(overview.loaded_at);
    }
    await showChosenFile();
  }, draft);
}

async function start() {
  drawNavbar("config");
  page.edit.addEventListener("click", () => edit());
  page["history-open"].addEventListener("click", openHistory);
  startPanels("config");
  orgs = await readOrganizations();
  const { admin, organizations } = orgs;
  page["instance-entry"].hidden = !admin;
  page["instance-entry"].replaceChildren(listRow({
    href: "#instance", data: { instance: "instance" }, name: "Instance", mark: statusShape("ok"),
    detail: "Its name, the default organization and how long things are kept", title: "The whole instance's settings: instance.yml, as a form" }));
  organization = chosenOrganization(organizations);

  const overview = await fetchJson(inOrganization("api/config", organization));
  files = overview.files;
  drawFiles(overview.loaded_at);
  // Said to administrators only while runs are not kept apart from the server (no Podman).
  page.separation.hidden = !admin || orgs.runs_separated;

  const activity = await fetch(inOrganization("api/activity", organization));
  page["activity-section"].hidden = !activity.ok;
  if (activity.ok) drawActivity(await activity.json());

  addEventListener("hashchange", () => showChosenFile().catch(() => drawFile(null)));
  if (!location.hash && files.length) {
    const first = files.find((file) => file.problems.length) ?? files[0];
    history.replaceState(history.state, "", `#${encodeURIComponent(first.path)}`);
  }
  await showChosenFile();
}

start().catch((error) => setText(page.status, `The config could not be read: ${error.message}`));
