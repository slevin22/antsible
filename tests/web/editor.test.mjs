// The editor's line-by-line comparison, shown before a file is saved.

import assert from "node:assert/strict";
import test   from "node:test";

import { lineDiff } from "../../antsible/web/editor.js";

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

test("a form's text keeps the comments at the top of the file it replaces", async () => {
  const { keepHeading } = await import("../../antsible/web/editor.js");
  const original = "# The web team.\n# Ask Sam before changing grants.\n\nname: Web\nmembers:\n  - everyone\n";
  assert.equal(keepHeading(original, "name: Web\n"), "# The web team.\n# Ask Sam before changing grants.\nname: Web\n");
  assert.equal(keepHeading("name: Web\n", "name: Webs\n"), "name: Webs\n");
  assert.equal(keepHeading(original, "# An example\nname: Web\n"), "# An example\nname: Web\n");
  assert.equal(keepHeading("", "name: Web\n"), "name: Web\n");
});
