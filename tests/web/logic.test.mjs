// =============================================================================
// Imports
// =============================================================================

import assert from "node:assert/strict";
import test   from "node:test";

import { antPlaces, attentionItems, countStatuses, endedSteps, handedOnLines, groupActivities, hasOnlySkips, headline, hostActivity,
         hostContinued, hostProgress, isQuiet, isSkippedEverywhere, isSlow, latestOutput,
         longestTasks, mapKind, mapLayout, markers, ringParts, shortHosts, shownStatus, splitHeading,
         splitLine, startsFolded, taskProgress } from "../../antsible/web/logic.js";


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

// A host that has finished every task its play has shown is done, not waiting, even before the
// run's summary. A free play lets each host go by itself; a linear one is done when all are.
test("a host that has finished all its tasks is done before the run ends", () => {
  const cells = [cell("a", "t1", "ok", 1, 2), cell("a", "t2", "ok", 2, 3),
                 cell("b", "t1", "ok", 1, 2), cell("b", "t2", "running", 2)];
  const of = (host) => cells.filter((item) => item.host === host);
  const play = (strategy) => ({ id: "p0", order: ["t1", "t2"], hosts: ["a", "b"], strategy });
  const ask = (strategy, now) => hostActivity(of("a"), RUNNING, { play: play(strategy), now, cellsOfHost: of }).state;
  // Free: a is done once nothing new has come for a few seconds; the pause between two tasks is not.
  assert.equal(ask("free", 4),        "waiting");
  assert.equal(ask("free", 10),       "done");
  assert.equal(ask("host_pinned", 10), "done");
  // Linear: a waits for b, which is still on the last task...
  assert.equal(ask("linear", 10),     "waiting");
  assert.equal(ask("",       10),     "waiting");
  // ...and is done when b is too, or has stopped.
  cells[3] = cell("b", "t2", "ok", 2, 4);
  assert.equal(ask("linear", 10),     "done");
  cells[3] = cell("b", "t2", "failed", 2, 4);
  assert.equal(hostActivity(of("a"), { ...RUNNING, totals: { b: { failures: 1 } } },
                            { play: play("linear"), now: 10, cellsOfHost: of }).state, "done");
  // A task the host has not done yet keeps it waiting; a finished run is done as before.
  assert.equal(hostActivity(of("a"), RUNNING, { play: { ...play("free"), order: ["t1", "t2", "t3"] },
                                               now: 10, cellsOfHost: of }).state, "waiting");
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

test("the map is slim for few hosts, wide for many, and bars beyond that", () => {
  const sizes = { slimHosts: 5, nameWidth: 180, boxWidth: 11, gapWidth: 6 };
  assert.equal(mapKind(5,   1000, sizes), "slim");
  assert.equal(mapKind(60,  1000, sizes), "wide");
  assert.equal(mapKind(200, 1000, sizes), "bars");
});

test("short host names drop only the domain every host shares", () => {
  const short = (hosts) => [...shortHosts(hosts).values()];
  assert.deepEqual(short(["a.x.com", "b.x.com"]),       ["a", "b"]);
  assert.deepEqual(short(["a.x.com", "a.y.com"]),       ["a.x", "a.y"]);
  assert.deepEqual(short(["web1", "web2"]),             ["web1", "web2"]);
  assert.deepEqual(short(["only.x.com"]),               ["only.x.com"]);
  assert.deepEqual(short(["10.0.0.1", "10.0.0.2"]),     ["10.0.0.1", "10.0.0.2"]);
});

test("a line splits around its host and joins back unchanged", () => {
  for (const [text, host] of [["ok: [web1]", "[web1]"], ["fatal: [a -> b]: FAILED! => {\"x\": [1]}", "[a -> b]"],
                              ["FAILED - RETRYING: [w]: Task [x] (2 left).", "[w]"], ["...ignoring", ""],
                              ["{\"list\": [1]}", ""]]) {
    const parts = splitLine(text);
    assert.equal(parts.host, host);
    assert.equal(parts.lead + parts.host + parts.rest, text);
  }
});

test("headings split into kind and name", () => {
  assert.deepEqual(splitHeading("TASK [web : Copy [x]]"),          { kind: "",        name: "web : Copy [x]" });
  assert.deepEqual(splitHeading("RUNNING HANDLER [Restart]"),      { kind: "Handler", name: "Restart" });
  assert.deepEqual(splitHeading("PLAY [Free run]"),                { kind: "Play",    name: "Free run" });
  assert.deepEqual(splitHeading("PLAY RECAP"),                     { kind: "",        name: "PLAY RECAP" });
});

test("progress counts the tasks seen so far", () => {
  const cells = [cell("a", "t1", "ok", 1, 2), cell("a", "t3", "running", 3)];
  assert.deepEqual(hostProgress(cells, ["t1", "t2", "t3", "t4"]), { done: 3, total: 4 });
  assert.deepEqual(hostProgress([], ["t1"]),                      { done: 0, total: 1 });
});

test("hosts at the same place share a marker unless one has stopped", () => {
  const groups = markers([{ name: "a", done: 3, state: "waiting" }, { name: "b", done: 3, state: "waiting" },
                          { name: "c", done: 3, state: "stopped" }, { name: "d", done: 1, state: "running" }]);
  assert.deepEqual(groups.map((group) => group.hosts), [["d"], ["a", "b"], ["c"]]);
});

test("ring parts add up to the hosts", () => {
  const parts = ringParts([{ state: "running" }, { state: "done" }, { state: "done" }]);
  assert.deepEqual(parts, [{ state: "running", count: 1 }, { state: "done", count: 2 }]);
});

test("the headline names the most serious thing", () => {
  const failed = { kind: "failed", cell: cell("a", "t", "failed", 1, 2) };
  const slow   = { kind: "slow",   cell: cell("b", "t", "running", 1) };
  assert.equal(headline(RUNNING, [failed, slow], 4).text, "One host stopped");
  assert.equal(headline(RUNNING, [failed, { ...failed, cell: cell("b", "t", "failed", 1, 2) }], 2).text,
               "Every host stopped");
  assert.equal(headline(RUNNING, [slow], 4).text,                    "One task is slow");
  assert.equal(headline(RUNNING, [], 4).text,                        "Running well");
  assert.equal(headline(DONE, [], 4).text,                           "Finished, no failures");
  assert.equal(headline({ outcome: "interrupted" }, [], 4).text,     "Run interrupted");
});

test("longest tasks use the slowest host and leave out skips", () => {
  const cells = { t1: [cell("a", "t1", "ok", 0, 2), cell("b", "t1", "running", 0)],
                  t2: [cell("a", "t2", "ok", 0, 3)], t3: [cell("a", "t3", "skipped", 0, 9)] };
  const found = longestTasks([{ id: "t1" }, { id: "t2" }, { id: "t3" }], (id) => cells[id], 5, 5);
  assert.deepEqual(found.map(({ task, seconds }) => [task.id, seconds]), [["t1", 5], ["t2", 3]]);
});

test("statuses are counted as they are shown", () => {
  const counts = countStatuses([cell("a", "t", "running", 1), cell("b", "t", "ok", 1, 2)], "interrupted");
  assert.deepEqual([counts.running, counts.interrupted, counts.ok], [0, 1, 1]);
});

test("a task's progress counts finished hosts by outcome and leaves the rest", () => {
  const cells    = [cell("a", "t", "failed", 0, 1), cell("b", "t", "ok", 0, 1),
                    cell("c", "t", "running", 0), cell("d", "t", "ok", 0, 2)];
  const progress = taskProgress(cells, 6);
  assert.deepEqual([progress.done, progress.total], [3, 6]);
  assert.deepEqual(progress.parts, [{ status: "ok", count: 2 }, { status: "failed", count: 1 }]);
});

test("a new task starts folded when most tasks in view are, or on a tie", () => {
  assert.equal(startsFolded(0, 0), false);
  assert.equal(startsFolded(0, 0, true), true);
  assert.equal(startsFolded(1, 3, true), false);
  assert.equal(startsFolded(3, 1), true);
  assert.equal(startsFolded(2, 2), true);
  assert.equal(startsFolded(1, 3), false);
});

test("ants go to running hosts in inventory order, lined up per task, up to a limit", () => {
  const cells = [cell("c", "t2", "running", 0), cell("a", "t1", "running", 0),
                 cell("b", "t1", "running", 0), cell("d", "t1", "ok", 0, 1)];
  assert.deepEqual(antPlaces(cells, ["a", "b", "c", "d"], 5),
                   [{ host: "a", task: "t1", slot: 0 }, { host: "b", task: "t1", slot: 1 },
                    { host: "c", task: "t2", slot: 0 }]);
  assert.equal(antPlaces(cells, ["a", "b", "c", "d"], 2).length, 2);
});

test("the map stays at the side while the log has room, and where it is put when chosen", () => {
  const sizes = { slimHosts: 5, nameWidth: 180, boxWidth: 11, gapWidth: 6, sideWidth: 400, logMin: 560 };
  assert.deepEqual(mapLayout(3,  500,  "auto", sizes), { place: "side", kind: "slim" });
  // A box per host at the side too, the map as wide as its boxes need (at least sideWidth).
  assert.deepEqual(mapLayout(8,  1400, "auto", sizes), { place: "side", kind: "wide", width: 400 });
  assert.deepEqual(mapLayout(60, 1500, "auto", sizes), { place: "side", kind: "wide", width: 876 });
  assert.deepEqual(mapLayout(60, 1400, "auto", sizes), { place: "top", kind: "wide" });
  assert.deepEqual(mapLayout(8,  800,  "auto", sizes), { place: "top", kind: "wide" });
  assert.deepEqual(mapLayout(8,  1400, "top",  sizes), { place: "top", kind: "wide" });
  assert.deepEqual(mapLayout(3,  1400, "top",  sizes), { place: "top", kind: "wide" });
  assert.deepEqual(mapLayout(80, 800,  "side", sizes), { place: "side", kind: "wide", width: 1108 });
  // On top, bars only when even the whole width cannot hold a box per host.
  assert.deepEqual(mapLayout(200, 1000, "top", sizes), { place: "top", kind: "bars" });
});

test("a workflow's done count includes every way a step can end", () => {
  assert.equal(endedSteps(["succeeded", "failed", "not needed", "running", "waiting", "waiting for approval"]), 3);
  assert.equal(endedSteps(["cancelled", "skipped", "interrupted"]), 3);
});

test("handed-on variables are shown compactly, and nothing when there are none", () => {
  assert.deepEqual(handedOnLines({}), []);
  assert.deepEqual(handedOnLines({ stats: {}, stats_withheld: [] }), []);
  assert.deepEqual(handedOnLines({ stats: { release: "1.0", count: 3, on: true, long: "x".repeat(80) }, stats_withheld: ["token"] }),
                   [`Handed on: release = 1.0, count = 3, on = true, long = ${"x".repeat(39)}…`, "Not handed on: token"]);
  assert.deepEqual(handedOnLines({ stats_withheld: ["a", "b"] }), ["Not handed on: a, b"]);
  assert.deepEqual(handedOnLines({ not_received: ["release"], not_received_why: "Deploy does not let variables be set at launch" }),
                   ["Not given release: Deploy does not let variables be set at launch"]);
});
