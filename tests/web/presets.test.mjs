// =============================================================================
// Imports
// =============================================================================

import assert from "node:assert/strict";
import test   from "node:test";

import { activeDirectory } from "../../antsible/web/presets.js";


// =============================================================================
// Tests
// =============================================================================

test("a domain, controller and account fill in the directory settings", () => {
  const values = activeDirectory({ domain: "corp.example.com", controller: "dc1", account: "search" });
  assert.equal(values.url,       "ldaps://dc1.corp.example.com");
  assert.equal(values.bind_dn,   "search@corp.example.com");
  assert.equal(values.user_base, "DC=corp,DC=example,DC=com");
  assert.match(values.user_filter,  /\{username\}/);
  assert.match(values.group_filter, /\{dn\}/);
});

test("full names are kept as given", () => {
  const given = { domain: "example.com", controller: "dc2.other.example.com" };
  assert.equal(activeDirectory({ ...given, account: "EX\\search" }).bind_dn, "EX\\search");
  assert.equal(activeDirectory({ ...given, account: "a@b.c" }).bind_dn,      "a@b.c");
  assert.equal(activeDirectory({ ...given, account: "" }).url,               "ldaps://dc2.other.example.com");
});

test("answers that are not names are refused", () => {
  assert.throws(() => activeDirectory({ domain: "corp",           controller: "dc1", account: "" }));
  assert.throws(() => activeDirectory({ domain: "a.b,DC=evil",    controller: "dc1", account: "" }));
  assert.throws(() => activeDirectory({ domain: "example.com",    controller: "",    account: "" }));
});

test("a yes or no preset answer is a real boolean, and the default removes it", async () => {
  globalThis.MutationObserver = class { observe() {} };
  globalThis.document = { documentElement: {}, getElementById: () => null, addEventListener() {} };
  const { presetYaml, setYesNo } = await import("../../antsible/web/preseteditor.js");
  const answers = {};
  setYesNo(answers, "go", "true");
  assert.deepEqual(answers, { go: true });
  setYesNo(answers, "go", "false");
  assert.deepEqual(answers, { go: false });
  // false is an answer, and survives into the file.
  assert.deepEqual(presetYaml({ label: "Dry", answers }).answers, { go: false });
  setYesNo(answers, "go", "");
  assert.deepEqual(answers, {});
});
