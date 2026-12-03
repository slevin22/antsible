import { test } from "node:test";
import assert from "node:assert/strict";
import { matcher } from "../../antsible/web/search.js";

test("plain words are found anywhere, every one of them, in any case", () => {
  const found = matcher("WEB prod");
  assert.ok(found("web01 is in production"));
  assert.ok(!found("web01 only"));
  assert.ok(matcher("")("anything"));
});

test("wildcards match one whole word of the text", () => {
  assert.ok(matcher("web*")("host web01"));
  assert.ok(!matcher("web*")("myweb01"));
  assert.ok(matcher("*.prod")("db1.prod"));
  assert.ok(matcher("web0?")("web07") && !matcher("web0?")("web070"));
});

test("a regular expression when asked, and one that cannot be read matches nothing", () => {
  assert.ok(matcher("^web0[1-3]$", { regex: true })("web02"));
  assert.ok(!matcher("^web0[1-3]$", { regex: true })("web04"));
  const broken = matcher("web(", { regex: true });
  assert.ok(!broken("web(") && broken.problem.startsWith("Not a regular expression"));
});
