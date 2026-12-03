// Writing a credential's definition, and changing one entry of credentials.yml in place.

import assert from "node:assert/strict";
import test   from "node:test";

import { credentialDefinition, spliceEntry } from "../../antsible/web/credentialform.js";

const FILE = [
  "# The web team's credentials.",
  "credentials:",
  "  web-ssh:",
  "    kind: ssh",
  "    description: Old words",
  "",
  "  web-become: { kind: become }",
  "onepassword:",
  "  token: op-token",
  ""].join("\n");

test("one entry is replaced and the rest of the file kept", () => {
  const changed = spliceEntry(FILE, 3, "web-ssh", credentialDefinition({ kind: "ssh", description: "New words", stored: "vault", links: {} }));
  assert.match(changed, /^# The web team's credentials\./);
  assert.match(changed, /description: New words/);
  assert.doesNotMatch(changed, /Old words/);
  assert.match(changed, /\n\n {2}web-become: \{ kind: become \}/);
  assert.match(changed, /onepassword:\n {2}token: op-token/);
});

test("a one-line entry is replaced on its own line", () => {
  const changed = spliceEntry(FILE, 7, "web-become", credentialDefinition({ kind: "become", description: "", stored: "env:BECOME", links: { password: "web-ssh.passphrase" } }));
  assert.match(changed, /web-become:/);
  assert.match(changed, /env:BECOME/);
  assert.match(changed, /web-ssh\.passphrase/);
  assert.match(changed, /\nonepassword:/);
});

test("defaults are left out of a definition", () => {
  assert.deepEqual(JSON.parse(JSON.stringify(credentialDefinition({ kind: "token", description: "", stored: "vault", links: {} }))), { kind: "token" });
});

test("a line pointing at the entry's first field still finds the entry", () => {
  const changed = spliceEntry(FILE, 4, "web-ssh", credentialDefinition({ kind: "ssh", description: "", stored: "vault", links: {} }));
  assert.equal(changed.match(/web-ssh:/g).length, 1);
  assert.doesNotMatch(changed, /Old words/);
});

test("an entry is cut out whole, leaving the others", () => {
  const changed = spliceEntry(FILE, 3, "web-ssh", null);
  assert.doesNotMatch(changed, /web-ssh|Old words/);
  assert.match(changed, /credentials:\n\n {2}web-become: \{ kind: become \}/);
  assert.match(changed, /onepassword:\n {2}token: op-token/);
});
