// The editor's line-by-line comparison, shown before a file is saved.

import assert from "node:assert/strict";
import test   from "node:test";

import { lineDiff } from "../../src/ansible_log_viewer/web/editor.js";

test("a changed line is shown removed, then added", () => {
  const lines = lineDiff("a\nb\nc", "a\nB\nc");
  assert.deepEqual(lines.map((line) => `${line.kind}:${line.text}`),
                   ["same:a", "removed:b", "added:B", "same:c"]);
});

test("unchanged lines far from a change are left out", () => {
  const before = Array.from({ length: 20 }, (_, index) => `line ${index}`).join("\n");
  const after  = before.replace("line 10", "line ten");
  const lines  = lineDiff(before, after);
  assert.equal(lines.length, 6);
  assert.ok(!lines.some((line) => line.text === "line 0"));
});

test("identical text has nothing to show", () => {
  assert.deepEqual(lineDiff("x\ny", "x\ny"), []);
});
