// Copying things: free names, a copy's name, and a credential's entry written again.

import assert from "node:assert/strict";
import test   from "node:test";

import { copiedEntry, freeName, renamed } from "../../antsible/web/clone.js";

test("a copy takes the first name not yet taken", () => {
  assert.deepEqual(freeName("web", () => false), { slug: "web-copy", number: 1 });
  const taken = new Set(["web-copy", "web-copy-2"]);
  assert.deepEqual(freeName("web", (name) => taken.has(name)), { slug: "web-copy-3", number: 3 });
});

test("a copy's name replaces the top-level name, or is added", () => {
  assert.equal(renamed("name: Web\nplaybook: site.yml\n", "Web copy"), "name: Web copy\nplaybook: site.yml\n");
  assert.equal(renamed("vars:\n  name: x\n", "Web copy"), "name: Web copy\nvars:\n  name: x\n");
});

test("a credential's entry is written again after itself under the new key", () => {
  const text = "credentials:\n  deploy-key: { kind: ssh }\n  api:\n    kind: token\n    description: x\n";
  assert.equal(copiedEntry(text, 3, "api", "api-copy"),
               "credentials:\n  deploy-key: { kind: ssh }\n  api:\n    kind: token\n    description: x\n  api-copy:\n    kind: token\n    description: x\n");
  assert.equal(copiedEntry(text, 2, "deploy-key", "deploy-key-copy").split("\n")[2], "  deploy-key-copy: { kind: ssh }");
  assert.equal(copiedEntry(text, 2, "missing", "x"), null);
});
