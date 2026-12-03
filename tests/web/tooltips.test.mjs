import { test } from "node:test";
import assert from "node:assert/strict";
import { titleFor } from "../../src/ansible_log_viewer/web/tooltips.js";

test("shared words get the shared tooltip", () => {
  assert.equal(titleFor("Review and save"), "See the change to the file, then save it");
  assert.equal(titleFor("  Cancel \n"), "Leave without saving");
});

test("adding buttons say what they add", () => {
  assert.equal(titleFor("Add a step"), "Add one more step");
  assert.equal(titleFor("Add an inventory"), "Add one more inventory");
});

test("editing a file as text names the file", () => {
  assert.equal(titleFor("Edit org.yml as text"), "Open org.yml in the code editor instead of the form");
});

test("other words get none", () => {
  assert.equal(titleFor("Launch"), "");
});
