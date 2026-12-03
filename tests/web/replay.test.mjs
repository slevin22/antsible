// Tests for replaying a finished run from its recording.

import assert from "node:assert/strict";
import test   from "node:test";

import { REPLAY_SECONDS, replayFrame, replaySpeed } from "../../src/ansible_log_viewer/web/replay.js";

const RUN   = { started: 100, ended: 160, outcome: "finished", totals: { a: { ok: 2 } } };
const FULL  = {
  run  : RUN,
  plays: [{ id: "p0", hosts: ["a", "b"] }],
  tasks: [{ id: "t1", play: "p0" }, { id: "t2", play: "p0" }],
  cells: [
    { id: "t1.0", task: "t1", host: "a", status: "ok",      started: 100, ended: 110, summary: "x" },
    { id: "t1.1", task: "t1", host: "b", status: "changed", started: 100, ended: 130, summary: "y" },
    { id: "t2.0", task: "t2", host: "a", status: "ok",      started: 120, ended: 150, summary: "z" },
  ],
};
const LOG   = {
  order : ["p0", "t1", "t2", "end"],
  groups: [
    { id: "p0",  task: null, lines: [["PLAY [x]", "heading", null, null, ""]] },
    { id: "t1",  task: "t1", lines: [["TASK [one]", "heading", null, null, ""],
                                    ["ok: [a]", "line", "t1.0", "ok", ""],
                                    ["changed: [b]", "line", "t1.1", "changed", ""]] },
    { id: "t2",  task: "t2", lines: [["TASK [two]", "heading", null, null, ""],
                                    ["ok: [a]", "line", "t2.0", "ok", ""]] },
    { id: "end", task: null, lines: [["PLAY RECAP", "heading", null, null, ""]] },
  ],
};

test("a replay frame shows only what had happened by then", () => {
  const { update, log } = replayFrame(FULL, LOG, 115, 1);
  assert.equal(update.run.outcome, "running");
  assert.deepEqual(update.tasks.map((task) => task.id), ["t1"]);
  assert.deepEqual(update.cells.map((cell) => [cell.id, cell.status]), [["t1.0", "ok"], ["t1.1", "running"]]);
  assert.equal(update.cells[1].summary, "");
  assert.deepEqual(log.order, ["p0", "t1"]);
  assert.deepEqual(log.groups[1].lines.map(([text]) => text), ["TASK [one]", "ok: [a]"]);
});

test("the last frame is the finished run, recap included", () => {
  const { update, log } = replayFrame(FULL, LOG, 160, 9);
  assert.equal(update.run.outcome, "finished");
  assert.equal(update.cells.length, 3);
  assert.deepEqual(log.order, ["p0", "t1", "t2", "end"]);
});

test("long runs replay faster so that no replay lasts longer than its limit", () => {
  assert.equal(replaySpeed({ started: 0, ended: 10 }), 1);
  assert.equal(replaySpeed({ started: 0, ended: REPLAY_SECONDS * 3 }), 3);
});
