// The launch confirmation marks values that differ from the template's own.

import assert from "node:assert/strict";
import test   from "node:test";

import { changedFrom } from "../../antsible/web/launchconfirm.js";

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

test("unused survey questions are named, singular and plural", async () => {
  const { unusedText } = await import("../../antsible/web/launchconfirm.js");
  assert.equal(unusedText(["a"]), "“a” is not used by any step, so its answer goes nowhere.");
  assert.equal(unusedText(["a", "b"]), "“a”, “b” are not used by any step, so their answers go nowhere.");
});

test("answers are shown as the person gave them", async () => {
  const { answerText } = await import("../../antsible/web/launchconfirm.js");
  assert.equal(answerText({ type: "yes or no" }, true), "yes");
  assert.equal(answerText({ type: "yes or no" }, false), "no");
  assert.equal(answerText({ type: "multiple choice" }, ["a", "b"]), "a, b");
  assert.equal(answerText({ type: "whole number" }, 0), "0");
  assert.match(answerText({ type: "password" }, "x"), /not shown/);
});
