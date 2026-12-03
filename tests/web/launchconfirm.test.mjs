// The launch confirmation marks values that differ from the template's own.

import assert from "node:assert/strict";
import test   from "node:test";

import { changedFrom } from "../../src/ansible_log_viewer/web/launchconfirm.js";

test("only values that really differ are marked", () => {
  assert.equal(changedFrom("web1", "web1", "limit"), false);
  assert.equal(changedFrom("web1", "web1,web2", "limit"), true);
  assert.equal(changedFrom("", undefined, "limit"), false);
  assert.equal(changedFrom(["a"], ["a"], "tags"), false);
  assert.equal(changedFrom([], ["a"], "tags"), true);
  assert.equal(changedFrom(false, undefined, "check"), false);
  assert.equal(changedFrom(false, true, "check"), true);
  assert.equal(changedFrom(0, 2, "verbosity"), true);
  assert.equal(changedFrom({ a: 1, b: 2 }, { b: 2, a: 1 }, "vars"), false);
});
