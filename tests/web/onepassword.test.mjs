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

test("the 1Password card shows only where the organization uses it and the server offers it", async () => {
  const { offersConnect, showsCard } = await import("../../antsible/web/onepassword.js");
  assert.equal(showsCard({ offered: true, used: false }), false);
  assert.equal(showsCard({ offered: true, used: true }), true);
  assert.equal(showsCard({ offered: false, used: true }), false);
  assert.equal(offersConnect({ offered: true, used: false }), true);
  assert.equal(offersConnect({ offered: false, used: false }), false);
  assert.equal(offersConnect({ offered: true, used: true }), false);
});

test("Kept in offers 1Password only while the server does, or for a credential kept there", async () => {
  const { placesFor } = await import("../../antsible/web/credentialform.js");
  const ids = (places) => places.map(([id]) => id);
  assert.deepEqual(ids(placesFor({ offered: true }, "vault")), ["vault", "op", "file", "env"]);
  assert.deepEqual(ids(placesFor({ offered: false }, "vault")), ["vault", "file", "env"]);
  assert.deepEqual(ids(placesFor({ offered: false }, "op://Lab/Router/token")), ["vault", "op", "file", "env"]);
});

test("each integration says whether it can work here and who has connected it", async () => {
  const { connectedText, readiness, switchText } = await import("../../antsible/web/integrations.js");
  const item = { id: "onepassword", built: true, installed: true, version: "2.30.0", organizations: [] };
  assert.equal(readiness(item), "Ready: op 2.30.0 is installed.");
  assert.match(readiness({ ...item, installed: false, version: null }), /not installed/);
  assert.equal(readiness({ id: "cyberark", built: false }), "Coming in a later release.");
  assert.equal(connectedText(item), "No organization has connected it yet.");
  assert.equal(connectedText({ ...item, organizations: [{}, {}] }), "Connected by 2 organizations:");
  assert.match(switchText(false), /^Switched off/);
});

test("saving one part of instance.yml keeps the rest", async () => {
  const { instanceDraft, instanceYaml } = await import("../../antsible/web/instanceform.js");
  const draft = instanceDraft({ instance: "Lab", default_organization: null, retention: { runs: { days: 30 } }, organizations: [],
                                instance_rest: { galaxy_keyring: "/etc/k.kbx", integrations: { onepassword: false },
                                                 template_defaults: { forks: 10 }, environments: { ansible: "2.20" } } });
  draft.integrations = {};
  const text = instanceYaml(draft);
  assert.doesNotMatch(text, /integrations/);
  assert.match(text, /^galaxy_keyring: \/etc\/k\.kbx$/m);
  assert.match(text, /^template_defaults: \{ forks: 10 \}$/m);
  assert.match(text, /ansible: "2\.20"/);
  assert.match(text, /days: 30/);
});

test("an instance with nothing kept for a set time writes no empty retention", async () => {
  const { instanceDraft, instanceYaml } = await import("../../antsible/web/instanceform.js");
  const draft = instanceDraft({ instance: "Antsible", retention: {}, organizations: [], instance_rest: {} });
  draft.integrations.onepassword = false;
  assert.equal(instanceYaml(draft), "name: Antsible\nintegrations: { onepassword: false }\n");
});
