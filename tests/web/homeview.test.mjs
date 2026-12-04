// Tests for the Home page's decisions.

import assert from "node:assert/strict";
import test   from "node:test";

import { ago, filterRuns, freshness, historyDays, finishedOrder, homeHeadline, outcomeOf, progressText }
  from "../../antsible/web/homeview.js";

const HOME = { running: [], needs_you: [], finished: [], config_problems: 0 };

test("the headline says what matters most, in one line", () => {
  assert.equal(homeHeadline(HOME), "No runs yet");
  assert.equal(homeHeadline({ ...HOME, finished: [{}] }), "All quiet");
  assert.equal(homeHeadline({ ...HOME, running: [{}] }), "1 run going, all well so far");
  assert.equal(homeHeadline({ ...HOME, needs_you: [{}], config_problems: 2 }), "2 things to look at");
  assert.equal(homeHeadline({ ...HOME, running: [{}, {}], needs_you: [{}] }),
               "2 runs going, 1 thing to look at");
});

test("times read in the largest whole unit", () => {
  assert.equal(ago(20), "just now");
  assert.equal(ago(300), "5 min ago");
  assert.equal(ago(7300), "2 h ago");
  assert.equal(ago(86400 * 3), "3 days ago");
});

test("runs are described by outcome and progress", () => {
  assert.deepEqual(outcomeOf({ outcome: "finished", trouble: 2 }), { status: "failed", text: "2 hosts in trouble" });
  assert.deepEqual(outcomeOf({ outcome: "interrupted", trouble: null }), { status: "interrupted", text: "Interrupted" });
  assert.deepEqual(outcomeOf({ outcome: "failed", trouble: 0 }), { status: "failed", text: "Failed" });
  assert.equal(progressText({ busy: 3, hosts: 4, trouble: 1 }), "3 of 4 hosts busy · 1 in trouble");
});

test("runs in trouble come first among the finished", () => {
  const runs = [{ id: "a", trouble: 0 }, { id: "b", trouble: 1 }, { id: "c", outcome: "interrupted" }];
  assert.deepEqual(finishedOrder(runs).map((run) => run.id), ["b", "c", "a"]);
});

test("runs filter by state, project and playbook name together", () => {
  const runs = [
    { id: "a", outcome: "running",  trouble: null, project: "web", playbook: "site.yml" },
    { id: "b", outcome: "finished", trouble: 2,    project: "web", playbook: "patch.yml" },
    { id: "c", outcome: "finished", trouble: 0,    project: "db",  playbook: "site.yml" },
  ];
  const ids = (found) => found.map((run) => run.id);
  assert.deepEqual(ids(filterRuns(runs, "all", "", "")), ["a", "b", "c"]);
  assert.deepEqual(ids(filterRuns(runs, "trouble", "", "")), ["b"]);
  assert.deepEqual(ids(filterRuns(runs, "finished", "", "SITE")), ["c"]);
  assert.deepEqual(ids(filterRuns(runs, "all", "web", "site")), ["a"]);
});

test("an inventory read over a week ago is stale", () => {
  const now = Date.parse("2026-12-10T12:00:00Z");
  assert.deepEqual(freshness("2026-12-10T09:00:00Z", now), { text: "read 3 h ago", stale: false });
  assert.deepEqual(freshness("2026-12-02T12:00:00Z", now), { text: "read 8 days ago", stale: true });
  assert.equal(freshness("", now), null);
});

test("history counts each local day's runs", () => {
  const now = new Date(2026, 11, 3, 15, 0).getTime() / 1000;
  const days = historyDays([[now - 3600, "ok"], [now - 3700, "failed"], [now - 86400, "ok"], [now - 30 * 86400, "ok"]], now);
  assert.equal(days.length, 14);
  assert.deepEqual(days.at(-1), { day: "2026-12-03", ok: 1, failed: 1, running: 0 });
  assert.deepEqual(days.at(-2), { day: "2026-12-02", ok: 1, failed: 0, running: 0 });
});

test("Home names environments whose build failed or that changed since they were built", async () => {
  const { environmentTrouble } = await import("../../antsible/web/homeview.js");
  const envs = [
    { slug: "a", name: "A", ready: true, status: { state: "built" } },
    { slug: "b", name: "B", ready: false, status: { state: "failed", message: "boom" } },
    { slug: "c", name: "C", ready: false, status: { state: "built", built: "img:old" } },
    { slug: "d", name: "D", ready: false, status: { state: "not built" } },
  ];
  assert.deepEqual(environmentTrouble(envs, true).map((item) => item.slug), ["b", "c"]);
  assert.deepEqual(environmentTrouble(envs, false), []);
});
