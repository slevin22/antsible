// The suggestions for people pickers: what the server knows, and bare names resolved.

import assert from "node:assert/strict";
import test   from "node:test";

globalThis.document = { createElement: () => ({}) };
const { suggestionsOf, resolvePrincipal } = await import("../../antsible/web/principals.js");

const KNOWN = [{ id: "local:pat", label: "Pat (local account)" }, { id: "local:tester", label: "tester (local account)" },
               { id: "oidc:pat", label: "pat (oidc)" }];

test("suggestions are the known people and the teams, never a wildcard", () => {
  const found = suggestionsOf({ known: KNOWN, extra: ["local:*", "everyone", "pam:sam", "local:pat"], teams: ["web"] });
  assert.deepEqual(found.options, ["local:pat", "local:tester", "oidc:pat", "pam:sam", "team:web"]);
  assert.equal(found.labels["local:pat"], "Pat (local account)");
  assert.equal(found.labels["team:web"], "Team web");
});

test("a bare name that matches exactly one person is that person", () => {
  const found = suggestionsOf({ known: KNOWN });
  assert.equal(resolvePrincipal("tester", found), "local:tester");
  assert.equal(resolvePrincipal("Tester", found), "local:tester");
  assert.equal(resolvePrincipal("pat", found), "pat");          // two matches: left as typed
  assert.equal(resolvePrincipal("nobody", found), "nobody");
  assert.equal(resolvePrincipal("pam:sam", found), "pam:sam");
});
