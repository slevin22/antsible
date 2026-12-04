// Decisions for the Home page: its one-line answer, and how runs are described in its lists.
// Nothing here touches the page.

// =============================================================================
// Imports
// =============================================================================

import { matcher } from "./search.js";

// =============================================================================
// Constants
// =============================================================================

const MINUTE = 60;
const HOUR   = 3600;
const DAY    = 86400;


// =============================================================================
// Core logic
// =============================================================================

function count(number, one, many = `${one}s`) {
  return `${number} ${number === 1 ? one : many}`;
}

// How long ago, in the largest whole unit: "just now", "5 min ago", "3 h ago", "2 days ago".
export function ago(seconds) {
  if (seconds < MINUTE) return "just now";
  if (seconds < HOUR)   return `${Math.floor(seconds / MINUTE)} min ago`;
  if (seconds < DAY)    return `${Math.floor(seconds / HOUR)} h ago`;
  return count(Math.floor(seconds / DAY), "day") + " ago";
}

// Past this, an inventory's hosts are shown as possibly out of date.
export const STALE_DAYS = 7;

// How fresh what was read at ``iso`` is: "read 3 days ago", and whether it is getting old.
export function freshness(iso, now = Date.now()) {
  const when = Date.parse(iso ?? "");
  if (Number.isNaN(when)) return null;
  const seconds = Math.max(0, (now - when) / 1000);
  return { text: `read ${ago(seconds)}`, stale: seconds > STALE_DAYS * DAY };
}

// A local day as YYYY-MM-DD.
export function dayOf(seconds) {
  const when = new Date(seconds * 1000);
  return `${when.getFullYear()}-${String(when.getMonth() + 1).padStart(2, "0")}-${String(when.getDate()).padStart(2, "0")}`;
}

// A project's runs over the last ``days`` local days, oldest first: each day with its runs
// that went well, failed, and still run.
export function historyDays(runs, now, days = 14) {
  const found = [];
  for (let back = days - 1; back >= 0; back -= 1) {
    const midday = new Date(now * 1000);
    midday.setHours(12, 0, 0, 0);
    midday.setDate(midday.getDate() - back);
    found.push({ day: dayOf(midday.getTime() / 1000), ok: 0, failed: 0, running: 0 });
  }
  const byDay = new Map(found.map((entry) => [entry.day, entry]));
  for (const [started, went] of runs) {
    const entry = byDay.get(dayOf(started));
    if (entry) entry[went] += 1;
  }
  return found;
}

// The page's answer to "how is everything?", in one line, loudest first.
export function homeHeadline(home) {
  const needs   = home.needs_you.length + (home.config_problems ? 1 : 0);
  const running = home.running.length;
  if (needs && running) return `${count(running, "run")} going, ${count(needs, "thing")} to look at`;
  if (needs)            return `${count(needs, "thing")} to look at`;
  if (running)          return `${count(running, "run")} going, all well so far`;
  if (home.finished.length) return "All quiet";
  return "No runs yet";
}

// A finished run's outcome in words and as a status: what to show beside its name.
export function outcomeOf(run) {
  if (run.outcome === "interrupted") return { status: "interrupted", text: "Interrupted" };
  // An inventory's read that could not read its source.
  if (run.outcome === "failed") return { status: "failed", text: "Failed" };
  if (run.trouble) return { status: "failed", text: `${count(run.trouble, "host")} in trouble` };
  return { status: "ok", text: "Finished" };
}

// A running run's progress in words.
export function progressText(run) {
  const parts = [`${run.busy} of ${count(run.hosts, "host")} busy`];
  if (run.trouble) parts.push(`${run.trouble} in trouble`);
  return parts.join(" · ");
}

// Recently finished runs, those in trouble first, each group newest first.
export function finishedOrder(runs) {
  const troubled = (run) => Boolean(run.trouble) || run.outcome === "interrupted";
  return [...runs.filter(troubled), ...runs.filter((run) => !troubled(run))];
}

// The Runs page's choices of state, each a test on a run description.
export const RUN_STATES = [
  ["all",      "All",        () => true],
  ["running",  "Running",    (run) => run.outcome === "running"],
  ["trouble",  "In trouble", (run) => Boolean(run.trouble) || run.outcome === "interrupted"],
  ["finished", "Finished",   (run) => run.outcome === "finished" && !run.trouble],
];

// The runs that match a state, a project ("" for any) and text in the playbook's name.
export function filterRuns(runs, state, project, text) {
  const test   = (RUN_STATES.find(([name]) => name === state) ?? RUN_STATES[0])[2];
  const wanted = matcher(text);
  return runs.filter((run) => test(run) && (!project || run.project === project) && wanted(run.playbook));
}

// Environments a person should know about: a build that failed, or one changed since it was
// built (runs go on in its last good image until it is built again by hand). Neither is built
// again by itself, so Home says so; never-built ones are being built and need nothing.
export function environmentTrouble(environments, podman) {
  if (!podman) return [];
  return environments.filter((item) => !item.ready).flatMap((item) => {
    if (item.status.state === "failed") {
      return [{ slug: item.slug, name: item.name, text: `Its build failed: ${item.status.message}` }];
    }
    if (item.status.built && item.status.state !== "building") {
      return [{ slug: item.slug, name: item.name, text: "Changed since it was built; runs use the last build until you build it again" }];
    }
    return [];
  });
}
