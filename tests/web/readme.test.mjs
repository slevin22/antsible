// =============================================================================
// Imports
// =============================================================================

import assert from "node:assert/strict";
import test   from "node:test";

import { readmeLink } from "../../antsible/web/readme.js";


// =============================================================================
// Tests
// =============================================================================

test("a readme's links go to the web or within it, never into Antsible", () => {
  assert.equal(readmeLink("https://docs.ansible.com/"), "https://docs.ansible.com/");
  assert.equal(readmeLink("#usage"), "#usage");
  assert.equal(readmeLink("docs/setup.md"), "#");
  assert.equal(readmeLink("/api/runs"), "#");
  assert.equal(readmeLink("http://example.com"), "#");
});
