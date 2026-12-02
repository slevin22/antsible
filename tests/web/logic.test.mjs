// =============================================================================
// Imports
// =============================================================================

import assert from "node:assert/strict";
import test   from "node:test";

import { attentionItems, groupActivities, hostActivity, hostContinued, hasOnlySkips, isQuiet, isSkippedEverywhere, latestOutput,
         isSlow, shownStatus, slotCapacity } from "../../src/ansible_log_viewer/web/logic.js";


// =============================================================================
// Helpers
// =============================================================================

const RUNNING = { outcome: "running",  totals: {} };
const DONE    = { outcome: "finished", totals: {} };

function cell(host, task, status, started, ended = null) {
  return { id: `${task}.${host}`, play: "p0", host, task, status, started, ended };
}

function context(cells, run, now = 100) {
  return { run, now,
           cellsOfHost: (host) => cells.filter((item) => item.host === host),
           cellsOfTask: (task) => cells.filter((item) => item.task === task) };
}

function kinds(cells, run, now) {
  return attentionItems(cells, context(cells, run, now)).map((item) => item.kind);
}


// =============================================================================
// Tests
// =============================================================================

test("unfinished work in a stopped run is interrupted", () => {
  assert.equal(shownStatus(cell("a", "t", "running", 1), "interrupted"), "interrupted");
  assert.equal(shownStatus(cell("a", "t", "running", 1), "running"),     "running");
});

test("a failure followed by more tasks is marked as continued", () => {
  const cells = [cell("a", "t1", "failed", 1, 2), cell("a", "t2", "ok", 3, 4)];
  assert.deepEqual(kinds(cells, RUNNING), ["continued"]);
});

test("a failure the final totals still count is not marked as continued", () => {
  const cells = [cell("a", "t1", "failed", 1, 2), cell("a", "always", "ok", 3, 4)];
  const run   = { outcome: "finished", totals: { a: { failures: 1, rescued: 0 } } };
  assert.deepEqual(kinds(cells, run), ["failed"]);
});

test("an earlier rescued failure stays continued when a later one counts", () => {
  const cells  = [cell("a", "t1", "failed", 1, 2), cell("a", "t2", "ok", 3, 4), cell("a", "t3", "failed", 5, 6)];
  const totals = { a: { failures: 1, rescued: 1 } };
  assert.equal(hostContinued(cells[0], cells, totals), true);
  assert.equal(hostContinued(cells[2], cells, totals), false);
});

test("a failure in an earlier play does not continue into a later one", () => {
  const cells = [cell("a", "t1", "failed", 1, 2), { ...cell("a", "t2", "ok", 3, 4), play: "p1" }];
  assert.equal(hostContinued(cells[0], cells, {}), false);
});

test("real problems are listed before handled ones", () => {
  const cells = [cell("a", "t1", "ignored", 1, 2), cell("b", "t1", "failed", 3, 4),
                 cell("c", "t1", "unreachable", 2, 3)];
  assert.deepEqual(kinds(cells, RUNNING), ["unreachable", "failed", "ignored"]);
});

test("slow means long in absolute terms and compared with other hosts", () => {
  const finished = [cell("a", "t", "ok", 0, 10), cell("b", "t", "ok", 0, 12)];
  const running  = cell("c", "t", "running", 0);
  assert.equal(isSlow(running, [...finished, running], 100), true);
  assert.equal(isSlow(running, [...finished, running], 25),  false);
  assert.equal(isSlow(running, [running], 100),              false);
});

test("activity says what each host is doing", () => {
  assert.equal(hostActivity([], RUNNING).state,                                     "waiting");
  assert.equal(hostActivity([cell("a", "t", "running", 1)], RUNNING).state,         "running");
  assert.equal(hostActivity([cell("a", "t", "ok", 1, 2)], RUNNING).state,           "waiting");
  assert.equal(hostActivity([cell("a", "t", "failed", 1, 2)], RUNNING).state,       "stopped");
  assert.equal(hostActivity([cell("a", "t", "ok", 1, 2)], DONE).state,              "done");
  assert.equal(hostActivity([cell("a", "t", "running", 1)],
                            { outcome: "interrupted" }).state,                      "stopped");
});

test("hosts doing the same thing are grouped with the longest wait", () => {
  const groups = groupActivities([
    { host: "a", state: "running", cell: cell("a", "t", "running", 5) },
    { host: "b", state: "running", cell: cell("b", "t", "running", 3) },
    { host: "c", state: "waiting", cell: null },
  ]);
  assert.deepEqual(groups.map((group) => [group.hosts.length, group.oldest]), [[2, 3], [1, null]]);
});

test("a task is quiet only when every host finished without trouble", () => {
  const good = [cell("a", "t", "ok", 1, 2), cell("b", "t", "skipped", 1, 2)];
  assert.equal(isQuiet(good, 2, "running"),                                   true);
  assert.equal(isQuiet(good, 3, "running"),                                   false);
  assert.equal(isQuiet([...good, cell("c", "t", "failed", 1, 2)], 3, "running"), false);
});

test("a task is skipped only while no host has run it", () => {
  const skipped = [cell("a", "t", "skipped", 1, 2), cell("b", "t", "skipped", 1, 2)];
  assert.equal(isSkippedEverywhere(skipped, 3),                                    true);
  assert.equal(isSkippedEverywhere([...skipped, cell("c", "t", "ok", 1, 2)], 3),   false);
  assert.equal(isSkippedEverywhere([], 3),                                         false);
});

test("a host that has only just started may still be about to skip", () => {
  const started = [cell("a", "t", "skipped", 1, 2), cell("b", "t", "running", 10)];
  assert.equal(isSkippedEverywhere(started, 11), true);
  assert.equal(isSkippedEverywhere(started, 13), false);
  assert.equal(hasOnlySkips(started),            false);
});

test("the latest output is the newest result that printed anything", () => {
  const cells = [{ ...cell("a", "t1", "ok", 1, 2),      latest: "first",  latestAt: 2 },
                 { ...cell("a", "t2", "changed", 3, 4), latest: "second", latestAt: 4 },
                 { ...cell("a", "t3", "skipped", 5, 6), latest: "",       latestAt: null }];
  assert.equal(latestOutput(cells).latest, "second");
  assert.equal(latestOutput([]), null);
});

test("slots give way to a bar when they would not fit", () => {
  const sizes = { slotWidth: 20, nameWidth: 320, maximum: 40 };
  assert.equal(slotCapacity(1000, sizes), 34);
  assert.equal(slotCapacity(5000, sizes), 40);
  assert.equal(slotCapacity(340, sizes),  8);
});
