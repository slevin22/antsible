// The Approvals page: approval steps waiting in the organization's running workflows. Each says
// what is asked and who started the run; those who may answer approve or deny it, with a
// reason that goes into the activity log.

// =============================================================================
// Imports
// =============================================================================

import { actionRow, rowButton }                              from "./actionrow.js";
import { drawBackdrops }                                     from "./backdrop.js";
import { element, emptyState, linkTo, pageParts, setText, sayProblem }   from "./dom.js";
import { plural }                                            from "./format.js";
import { input }                                             from "./forms.js";
import { drawNavbar }                                        from "./navbar.js";
import { chosenOrganization, inOrganization, readOrganizations } from "./orgs.js";
import { fetchJson, send }                                   from "./session.js";
import { statusShape }                                       from "./shapes.js";


// =============================================================================
// Constants
// =============================================================================

const page = pageParts(["count", "approvals"]);
const REFRESH_MS = 5000;

// What the list was last drawn from.
let drawnKey = "";
let organization = "";


// =============================================================================
// Drawing
// =============================================================================

function waited(item) {
  const minutes = Math.floor((Date.now() / 1000 - item.asked_at) / 60);
  const since = minutes < 1 ? "just now" : `${plural(minutes, "minute")} ago`;
  if (!item.wait) return `asked ${since}`;
  const left = item.wait - minutes;
  return `asked ${since} · ${left > 0 ? `${plural(left, "minute")} left` : "time is up"}, then ${item.when_late === "wait" ? "it keeps waiting" : "it is denied"}`;
}

function approvalRow(item) {
  const reason = input("", "Why (optional; kept in the activity log)");
  reason.setAttribute("aria-label", `Reason for ${item.workflow}, ${item.step}`);
  const actions = [];
  if (item.can_answer) {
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
    actions.push(yes, no);
  }
  const run = linkTo(`${item.workflow}`, `workflow.html${inOrganization("", organization)}#${encodeURIComponent(item.run)}`,
                     "Open this workflow run");
  run.className = "home-run-name";
  const body = [run, element("span", "small", item.message || `${item.step} needs approval.`),
                element("span", "small muted", `${item.project} · started by ${item.who}${item.own ? " (you)" : ""} · ${waited(item)}`)];
  if (item.can_answer) body.push(reason);
  else body.push(element("span", "small muted", item.own && item.by.length
    ? "You started this run, so someone else approves it."
    : `Waiting for ${item.by.join(", ")}.`));
  return actionRow({ mark: statusShape("running"), body, actions, label: `${item.workflow}, ${item.step}` });
}


// =============================================================================
// Loading
// =============================================================================

async function refresh() {
  const { approvals } = await fetchJson(inOrganization("api/approvals", organization));
  const mine = approvals.filter((item) => item.can_answer).length;
  setText(page.count, approvals.length ? `${plural(approvals.length, "approval")} waiting · ${mine} for you to answer` : "");
  // Redrawn when something changed, and each minute for the times shown, but never while a
  // reason is being typed.
  const typing = [...page.approvals.querySelectorAll("input")].some((box) => box.value);
  const key = JSON.stringify(approvals) + (typing ? drawnKey.slice(-12) : String(Math.floor(Date.now() / 60000)).padStart(12));
  if (key === drawnKey) return;
  drawnKey = key;
  page.approvals.replaceChildren(...(approvals.length ? approvals.map(approvalRow)
    : [emptyState("Nothing is waiting for approval.", "workflows/approvals")]));
}

async function start() {
  drawNavbar("approvals");
  drawBackdrops();
  organization = chosenOrganization((await readOrganizations()).organizations);
  await refresh();
  setInterval(() => refresh().catch(() => {}), REFRESH_MS);
}

start().catch((error) => setText(page.count, `Approvals could not be read: ${error.message}`));
