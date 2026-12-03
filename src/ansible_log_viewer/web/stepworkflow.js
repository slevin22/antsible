// On the run page of a workflow step: the workflow it belongs to, drawn live beside the step's
// own output, and, when asked, following the workflow from step to step as each one starts.

// =============================================================================
// Imports
// =============================================================================

import { element, setText }  from "./dom.js";
import { drawGraph }         from "./graph.js";
import { inOrganization }    from "./orgs.js";


// =============================================================================
// Constants
// =============================================================================

const POLL_MS        = 1500;
const FOLLOW_STORAGE = "antsible-follow-workflow";
const STATE_TEXT     = { running: "running", succeeded: "succeeded", failed: "failed",
                         cancelled: "cancelled", interrupted: "interrupted" };

let watching = null;


// =============================================================================
// Helpers
// =============================================================================

function following(workflowRun) {
  try {
    return sessionStorage.getItem(FOLLOW_STORAGE) === workflowRun;
  } catch {
    return false;
  }
}

function setFollowing(workflowRun, on) {
  try {
    if (on) sessionStorage.setItem(FOLLOW_STORAGE, workflowRun);
    else sessionStorage.removeItem(FOLLOW_STORAGE);
  } catch {
    // Following then lasts only while this page is open.
  }
}

function openRun(organization, runId) {
  location.hash = encodeURIComponent(runId);
  location.reload();
}


// =============================================================================
// Core logic
// =============================================================================

// Show ``workflowRun`` in ``parts`` ({section, title, follow, graph}) while the page shows the
// step ``stepRun``. Called again for the same run, it does nothing.
export function watchWorkflow(parts, organization, workflowRun, stepRun) {
  if (watching?.workflowRun === workflowRun && watching.stepRun === stepRun) return;
  clearTimeout(watching?.timer);
  watching = { workflowRun, stepRun, timer: null, drawn: "" };
  if (new URLSearchParams(location.search).has("follow")) setFollowing(workflowRun, true);
  parts.section.hidden = false;
  parts.follow.checked = following(workflowRun);
  parts.follow.onchange = () => setFollowing(workflowRun, parts.follow.checked);

  async function poll() {
    const mine = watching;
    try {
      const response = await fetch(inOrganization(`api/workflow-run?run=${encodeURIComponent(workflowRun)}`, organization));
      if (!response.ok || mine !== watching) return;
      const run = await response.json();
      const link = element("a", "", run.definition.name);
      link.href  = `workflow.html${inOrganization("", organization)}#${encodeURIComponent(workflowRun)}`;
      parts.title.replaceChildren("Workflow: ", link, ` · ${STATE_TEXT[run.state] ?? run.state}`);
      const here = Object.entries(run.steps).find(([, step]) => step.run === stepRun)?.[0] ?? null;
      const key  = JSON.stringify(run.steps);
      if (key !== mine.drawn) {
        mine.drawn = key;
        drawGraph(parts.graph, run.definition.steps, run.steps, (step) => {
          const target = run.steps[step.name]?.run;
          if (target && target !== stepRun) openRun(organization, target);
        }, here, { layout: run.definition.layout, notes: run.definition.notes });
      }
      // Following: once this step has ended, go to a step that is running now.
      const mineEnded = here && !["waiting", "running"].includes(run.steps[here].state);
      const next = Object.values(run.steps).find((step) => step.state === "running" && step.run && step.run !== stepRun);
      if (parts.follow.checked && mineEnded && next) {
        openRun(organization, next.run);
        return;
      }
      setText(parts.note, parts.follow.checked && run.state !== "running" ? "The workflow has ended." : "");
      if (run.state === "running") mine.timer = setTimeout(poll, POLL_MS);
    } catch {
      mine.timer = setTimeout(poll, POLL_MS * 2);
    }
  }
  poll();
}
