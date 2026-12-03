// Names typed for new folders and files.

import assert from "node:assert/strict";
import test   from "node:test";

import { folderNameFor } from "../../antsible/web/forms.js";

test("capitals and spaces become lowercase and underscores", () => {
  assert.equal(folderNameFor("Web Site"), "web_site");
  assert.equal(folderNameFor("deploy-web"), "deploy-web");
  assert.equal(folderNameFor("Nightly\tPatch 2"), "nightly_patch_2");
});
