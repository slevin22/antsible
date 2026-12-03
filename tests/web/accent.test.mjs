// Which accent a page shows: one's own choice, else the organization's, else the scheme's.

import assert from "node:assert/strict";
import test   from "node:test";

globalThis.MutationObserver = class { observe() {} };
globalThis.document = { documentElement: {} };
const { effectiveAccent } = await import("../../src/ansible_log_viewer/web/accent.js");

test("one's own color wins, then the organization's", () => {
  assert.equal(effectiveAccent("#112233", "#445566"), "#112233");
  assert.equal(effectiveAccent(undefined, "#445566"), "#445566");
  assert.equal(effectiveAccent("scheme", "#445566"), "");
  assert.equal(effectiveAccent(undefined, ""), "");
  assert.equal(effectiveAccent("not a color", "#445566"), "#445566");
});
