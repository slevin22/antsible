// The palette ranks what matches what was typed: every word found, earlier and at word starts first.

import assert from "node:assert/strict";
import test   from "node:test";

import { score } from "../../src/ansible_log_viewer/web/palette.js";

test("matches need every word, and word starts rank first", () => {
  assert.equal(score("Deploy web · Website", "zzz"), -1);
  assert.ok(score("Deploy web · Website", "dep web") >= 0);
  assert.ok(score("Deploy web", "web") < score("Cobweb", "web"));
  assert.ok(score("Deploy", "dep") < score("Deploy web", "web"));
});
