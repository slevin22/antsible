// For a run Antsible started: what was asked of it, and the Cancel, Run again, and Edit and
// relaunch buttons.
// Runs started outside Antsible have no launch record, and show neither.

// =============================================================================
// Imports
// =============================================================================

import { element, setText, linkTo, helpLink } from "./dom.js";
import { sizeText }          from "./format.js";
import { inOrganization }    from "./orgs.js";
import { send }              from "./session.js";
import { watchWorkflow }     from "./stepworkflow.js";


// =============================================================================
// Constants
// =============================================================================

const ASKED = [
  ["limit",     "Limit",        (value) => value],
  ["tags",      "Only tags",    (value) => value.join(", ")],
  ["skip_tags", "Skip tags",    (value) => value.join(", ")],
  ["check",     "Check run",    (value) => (value ? "yes" : "")],
  ["diff",      "Show changes", (value) => (value ? "yes" : "")],
  ["verbosity", "Detail",       (value) => (value ? String(value) : "")],
];

let shown = { runId: null, organization: "", launch: null, state: "" };


// =============================================================================
// Drawing
// =============================================================================

const link = linkTo;

function facts(launch, organization) {
  const list = element("dl", "facts");
  const add  = (term, value) => {
    if (!value) return;
    const holder = element("dd");
    holder.append(value);
    list.append(element("dt", "", term), holder);
  };
  const place = inOrganization("", organization);
  add("Template", link(launch.template, `launch.html${place}#${encodeURIComponent(launch.project_slug)}/${encodeURIComponent(launch.template_slug)}`));
  add("Project", link(launch.project, `projects.html${place}#${encodeURIComponent(launch.project_slug)}`));
  if (launch.workflow_run) {
    add("Workflow run", link(`${launch.step} step of ${launch.workflow_run}`, `workflow.html${place}#${encodeURIComponent(launch.workflow_run)}`));
  }
  add("Started by", launch.who);
  add("Preset", launch.preset_label ?? launch.asked.preset);
  for (const [name, term, show] of ASKED) add(term, show(launch.asked[name]));
  for (const [name, value] of Object.entries(launch.asked.answers ?? {})) {
    add(launch.labels?.[name] ?? name, Array.isArray(value) ? value.join(", ") : String(value));
  }
  for (const name of launch.asked.secret_answers ?? []) {
    add(launch.labels?.[name] ?? name, "given, never kept");
  }
  for (const [name, value] of Object.entries(launch.asked.variables)) {
    add(name, typeof value === "string" ? value : JSON.stringify(value));
  }
  add("Cancelled by", launch.cancelled_by);
  if (launch.message) add("Note", launch.message);
  return list;
}

function draw(parts) {
  const { launch } = shown;
  parts.section.hidden = !launch;
  parts.cancel.hidden  = !launch?.can_cancel || !["queued", "running"].includes(launch.state);
  parts.again.hidden   = !launch?.can_again  ||  ["queued", "running"].includes(launch.state);
  if (parts.edit) {
    parts.edit.hidden = parts.again.hidden;
    // The Launch page fills its form from this run, to change before running.
    if (launch) parts.edit.href = `launch.html${inOrganization(`?from=${encodeURIComponent(shown.runId)}`, shown.organization)}#${encodeURIComponent(launch.project_slug)}/${encodeURIComponent(launch.template_slug)}`;
  }
  parts.cancel.textContent = "Cancel";
  if (launch) parts.body.replaceChildren(facts(launch, shown.organization));
}

// The files a run left in its ANTSIBLE_ARTIFACTS folder, each to download, with its checksum.
async function drawArtifacts(parts, organization, runId) {
  if (!parts) return;
  const response = await fetch(inOrganization(`api/runs/${encodeURIComponent(runId)}/artifacts`, organization));
  const found = response.ok ? await response.json() : { files: [], skipped: [] };
  const none = !found.files.length && !found.skipped.length;
  // A run Antsible started has the folder to leave files in; say so while there are none.
  parts.section.hidden = none && !shown.launch;
  if (none) {
    const hint = element("p", "small muted",
      "To keep files with a run, have the playbook write them into the folder in $ANTSIBLE_ARTIFACTS (lookup('env', 'ANTSIBLE_ARTIFACTS')). ");
    hint.append(helpLink("artifacts/files-runs-leave", "How a playbook leaves files with a run, in the Guide"));
    parts.body.replaceChildren(hint);
    return;
  }
  parts.body.replaceChildren(...found.files.map((file) => {
    const row  = element("div", "artifact-file");
    const link = element("a", "mono", file.name);
    link.href  = inOrganization(`api/runs/${encodeURIComponent(runId)}/artifact?name=${encodeURIComponent(file.name)}`, organization);
    link.setAttribute("download", file.name.split("/").pop());
    const sum = element("span", "small muted mono", `${sizeText(file.size)} · sha256 ${file.sha256.slice(0, 12)}…`);
    sum.title = file.sha256;
    row.append(link, sum);
    return row;
  }), ...(found.skipped.length ? [element("p", "small muted", `Not kept: ${found.skipped.join(", ")}`)] : []));
}

async function read(organization, runId) {
  const response = await fetch(inOrganization(`api/launch-of?run=${encodeURIComponent(runId)}`, organization));
  return response.ok ? response.json() : null;
}


// =============================================================================
// Core logic
// =============================================================================

// Called on every poll. Fetches the launch record when the run or its state changes.
export async function showLaunch(parts, organization, runId, outcome) {
  if (shown.runId === runId && shown.state === outcome) return;
  const launch = runId ? await read(organization, runId) : null;
  shown = { runId, organization, launch, state: outcome };
  draw(parts);
  if (outcome !== "running") drawArtifacts(parts.artifacts, organization, runId).catch(() => {});
  if (launch?.workflow_run && parts.workflow) watchWorkflow(parts.workflow, organization, launch.workflow_run, runId);
}

export function wireLaunchButtons(parts, problem) {
  parts.cancel.addEventListener("click", async () => {
    parts.cancel.disabled = true;
    const result = await send("api/runs/cancel", { org: shown.organization, run: shown.runId });
    parts.cancel.disabled = false;
    if (!result.ok) problem(result.body.error);
    else setText(parts.cancel, "Cancelling…");
  });
  parts.again.addEventListener("click", async () => {
    parts.again.disabled = true;
    const result = await send("api/runs/again", { org: shown.organization, run: shown.runId });
    parts.again.disabled = false;
    if (!result.ok) {
      problem(result.body.error);
      return;
    }
    // Only the address's run changes, so load the page again to wait for the new run.
    location.hash = encodeURIComponent(result.body.run);
    location.reload();
  });
}
