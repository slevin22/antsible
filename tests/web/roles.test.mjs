import { test } from "node:test";
import assert from "node:assert/strict";
import { roleFileName, roleUse } from "../../antsible/web/roles.js";

test("a role says how it is used, or that it is not in the project", () => {
  assert.equal(roleUse({ path: "roles/web", used_by: 1 }), "used by 1 playbook");
  assert.equal(roleUse({ path: "roles/web", used_by: 3 }), "used by 3 playbooks");
  assert.equal(roleUse({ path: null, used_by: 0 }), "not in this project");
});

test("a role's files are named from inside its folder", () => {
  const role = { path: "roles/web" };
  assert.equal(roleFileName(role, { path: "roles/web/tasks/main.yml" }), "tasks/main.yml");
  assert.equal(roleFileName(role, { path: "elsewhere/x.yml" }), "elsewhere/x.yml");
});
