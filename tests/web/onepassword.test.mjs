// 1Password on the Credentials page: references made from a vault, item and field, and the
// line credentials.yml gains when 1Password is connected.

import assert from "node:assert/strict";
import test   from "node:test";

import { referenceOf, withTokenNamed } from "../../antsible/web/onepassword.js";

test("a reference names the vault, the item, then the field, with its section when it has one", () => {
  assert.equal(referenceOf("Production", "Database", { label: "password", section: "" }), "op://Production/Database/password");
  assert.equal(referenceOf("Lab", "Router", { label: "token", section: "API" }), "op://Lab/Router/API/token");
});

test("connecting names the token's credential in credentials.yml, adding it when needed", () => {
  const named = "# The credential holding this organization's 1Password service-account token.\nonepassword:\n  token: onepassword-token\n";
  const entry = "  # The 1Password service account's token; the token itself is in Antsible's vault.\n"
    + "  onepassword-token:\n    kind: token\n    description: 1Password service account\n";
  assert.equal(withTokenNamed(null, "onepassword-token"), named);
  assert.equal(withTokenNamed(null, "onepassword-token", true), `credentials:\n${entry}\n${named}`);
  assert.equal(withTokenNamed("credentials:\n  db: { kind: password }\n", "onepassword-token", true),
               `credentials:\n${entry}  db: { kind: password }\n\n${named}`);
  assert.equal(withTokenNamed("credentials: {}\n", "onepassword-token", true), `credentials:\n${entry}\n${named}`);
});
