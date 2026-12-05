// The Approvals page: approval steps waiting in the organization's running workflows. Each says
// what is asked and who started the run; those who may answer approve or deny it, with a
// reason that goes into the activity log.

// =============================================================================
// Imports
// =============================================================================

import { rowButton }                                     from "./actionrow.js";
import { confirmAction }                                 from "./confirm.js";
import { bulkOutcome }                                   from "./removal.js";
import { drawBackdrops }                                     from "./backdrop.js";
import { dataTable }                                         from "./datatable.js";
import { element, linkTo, pageParts, setText, sayProblem }   from "./dom.js";
import { plural, timeNode }                                  from "./format.js";
import { input }                                             from "./forms.js";
import { ago }                                               from "./homeview.js";
import { drawNavbar }                                        from "./navbar.js";
import { chosenOrganization, inOrganization, readOrganizations } from "./orgs.js";
import { fetchJson, send }                                   from "./session.js";


// =============================================================================
// Constants
// =============================================================================

const page = pageParts(["count", "approvals"]);
const REFRESH_MS = 5000;

// What the table was last drawn from.
let drawnKey = "";
let organization = "";
let table = null;
// Whether "For me" has been switched on for the first time yet (it starts on when something is
// for the person; after that it is theirs to change).
let started = false;


// =============================================================================
// Drawing
// =============================================================================

// When an approval's time is up: the moment it asked plus its wait (in minutes), in seconds.
const lateAt = (item) => (item.wait ? item.asked_at + item.wait * 60 : null);

// The buttons of one row: a reason, then Approve and Deny, for those who may answer. Others see
// who may in the Who may approve column.
function approvalActions(item) {
  if (!item.can_answer) return [];
  const reason = input("", "Why (optional; kept in the activity log)");
  reason.classList.add("approval-reason");
  reason.setAttribute("aria-label", `Reason for ${item.workflow}, ${item.step}`);
  const yes = rowButton("Approve", `Let ${item.workflow} go on past ${item.step}`, "button-primary");
  const no  = rowButton("Deny", `Stop ${item.workflow} at ${item.step}`);
  for (const [button, approve] of [[yes, true], [no, false]]) {
    button.addEventListener("click", async () => {
      yes.disabled = no.disabled = true;
      const result = await send("api/approvals/decide", { org: organization, run: item.run, step: item.step,
                                                           approve, reason: reason.value.trim() });
      if (!result.ok) sayProblem(page.count, result.body);
      await refresh();
    });
  }
  return [reason, yes, no];
}

// The page's status line, kept in view a while after a bulk action (the refresh would reset it).
let reportedAt = 0;
function report(text) {
  reportedAt = Date.now();
  setText(page.count, text);
}

// Several approvals at once: one confirmation with one reason for them all, then one request each.
async function decideMany(rows, skipped, approve) {
  const detail = element("div");
  const list = element("ul", "small removal-list");
  list.append(...rows.slice(0, 20).map((item) => element("li", "", `${item.workflow}, ${item.step}`)));
  if (rows.length > 20) list.append(element("li", "muted", `and ${rows.length - 20} more`));
  const reason = input("", "Why (optional; kept in the activity log)");
  reason.setAttribute("aria-label", "Reason for all of them");
  detail.append(list, element("p", "small muted", "The same reason is kept in the activity log for each."), reason);
  const word = approve ? "Approve" : "Deny";
  if (!await confirmAction(`${word} ${plural(rows.length, "approval")}?`, detail, `${word} ${rows.length === 1 ? "it" : "them"}`,
                           "Cancel", !approve)) return false;
  const refused = [];
  let done = 0;
  for (const item of rows) {
    const result = await send("api/approvals/decide", { org: organization, run: item.run, step: item.step, approve, reason: reason.value.trim() });
    if (result.ok) done += 1;
    else refused.push(`${item.workflow}, ${item.step}: ${result.body.error ?? "refused"}`);
  }
  await refresh();
  report(bulkOutcome(`${approve ? "Approved" : "Denied"} ${plural(done, "approval")}.`, "approval",
                     [[skipped, "not yours to answer"], [refused.length, `refused (${refused.join("; ")})`]]));
  return true;
}

function lateCell(item) {
  const at = lateAt(item);
  if (at === null) return element("span", "small muted", "No time limit");
  const cell = element("span");
  const over = at <= Date.now() / 1000;
  cell.append(timeNode(at), element("span", `small ${over ? "failed" : "muted"}`,
    ` · ${over ? "time is up" : "then"}, ${item.when_late === "wait" ? "it keeps waiting" : "it is denied"}`));
  return cell;
}

function approversCell(item) {
  const cell = element("span");
  cell.append(element("span", "", item.by.join(", ") || "Nobody named"));
  if (item.own && item.by.length && !item.can_answer) cell.append(element("span", "small muted", " · you started this run, so someone else approves it"));
  return cell;
}

const COLUMNS = [
  { key: "workflow", label: "Workflow", fixed: true, value: (item) => item.workflow,
    render: (item) => linkTo(item.workflow, `workflow.html${inOrganization("", organization)}#${encodeURIComponent(item.run)}`, `Open this workflow run (${item.project})`) },
  { key: "step", label: "Step", value: (item) => item.step },
  { key: "message", label: "Message", value: (item) => item.message || `${item.step} needs approval.` },
  { key: "project", label: "Project", shown: false, value: (item) => item.project },
  { key: "who", label: "Asked by", value: (item) => `${item.who}${item.own ? " (you)" : ""}`, className: "small" },
  // Tells apart two runs of one workflow waiting at the same step.
  { key: "started", label: "Run started", searched: false, value: (item) => item.started ?? "",
    render: (item) => timeNode(item.started, { never: "—" }), className: "small" },
  { key: "since", label: "Waiting since", searched: false, value: (item) => item.asked_at,
    render: (item) => timeNode(item.asked_at, { text: ago(Date.now() / 1000 - item.asked_at) }) },
  { key: "late", label: "Late at", searched: false, value: (item) => lateAt(item) ?? Number.MAX_SAFE_INTEGER, render: lateCell },
  { key: "by", label: "Who may approve", value: (item) => item.by, render: approversCell },
];

function drawTable(approvals) {
  if (!table) {
    table = dataTable(page.approvals, approvals, {
      id: "approvals", columns: COLUMNS, sort: "since", noun: "approval", search: "Find approvals",
      rowKey: (item) => `${item.run}/${item.step}`, actions: approvalActions,
      select: {
        label: (item) => `${item.workflow}, ${item.step}`,
        actions: [
          { text: "Approve", title: "Let each ticked workflow go on past its step, with one reason", allowed: (item) => item.can_answer,
            run: (rows, skipped) => decideMany(rows, skipped, true) },
          { text: "Deny", title: "Stop each ticked workflow at its step, with one reason", allowed: (item) => item.can_answer,
            run: (rows, skipped) => decideMany(rows, skipped, false) },
        ],
      },
      filters: [
        { key: "mine", label: "For me", kind: "tick", match: (item) => item.can_answer },
        { key: "workflow", label: "Workflow", options: (found) => [...new Set(found.map((item) => item.workflow))].sort().map((name) => [name, name]),
          match: (item, value) => item.workflow === value },
      ],
      empty: "Nothing is waiting for approval. An approval is a workflow step that waits for a person to approve or deny it. Add one with Add a step in a workflow.",
      howTo: "workflows/approvals", noMatch: "No approval matches these filters.",
    });
  }
  if (approvals !== null) table.draw(approvals);
  // For me starts on when something is waiting for this person; the engine has no way to start a
  // tick pressed, so it is pressed as the person would.
  if (approvals && !started) {
    started = true;
    const tick = page.approvals.querySelector(".table-bar > label.tick input");
    if (tick && approvals.some((item) => item.can_answer)) {
      tick.checked = true;
      tick.dispatchEvent(new Event("change"));
    }
  }
}


// =============================================================================
// Loading
// =============================================================================

async function refresh() {
  const { approvals } = await fetchJson(inOrganization("api/approvals", organization));
  const mine = approvals.filter((item) => item.can_answer).length;
  if (Date.now() - reportedAt > 15000) setText(page.count, approvals.length ? `${plural(approvals.length, "approval")} waiting · ${mine} for you to answer` : "");
  // Redrawn when something changed, and each minute for the times shown, but never while a
  // reason is being typed.
  const typing = [...page.approvals.querySelectorAll(".table-actions input")].some((box) => box.value);
  const key = JSON.stringify(approvals) + (typing ? drawnKey.slice(-12) : String(Math.floor(Date.now() / 60000)).padStart(12));
  if (key === drawnKey) return;
  drawnKey = key;
  drawTable(approvals);
}

async function start() {
  drawNavbar("approvals");
  drawBackdrops();
  organization = chosenOrganization((await readOrganizations()).organizations);
  drawTable(null);
  await refresh();
  setInterval(() => refresh().catch(() => {}), REFRESH_MS);
}

start().catch((error) => setText(page.count, `Approvals could not be read: ${error.message}`));
