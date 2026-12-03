// Writing a project's file from the form.

import assert from "node:assert/strict";
import test   from "node:test";

import { projectYaml } from "../../src/ansible_log_viewer/web/projectform.js";

test("one repository is written as repository, several by name", () => {
  const one = projectYaml({ name: "Site", description: "", owner: "", repositories: [
    { name: "main", kind: "git", address: "https://example.test/site.git", branch: "" }] });
  assert.equal(one, "name: Site\nrepository: { git: https://example.test/site.git }\n");
  const two = projectYaml({ name: "Site", description: "Two", owner: "team:web", repositories: [
    { name: "app", kind: "git", address: "git@example.test:app.git", branch: "main" },
    { name: "roles", kind: "path", path: "/srv/roles" }] });
  assert.equal(two, [
    "name: Site", "description: Two", "owner: team:web", "repositories:",
    "  app: { git: git@example.test:app.git, branch: main }", "  roles: { path: /srv/roles }", ""].join("\n"));
});

test("repositories with nowhere to read from are left out", () => {
  const text = projectYaml({ name: "Site", description: "", owner: "", repositories: [
    { name: "main", kind: "git", address: "", branch: "" }] });
  assert.equal(text, "name: Site\n");
});

test("text that would break an inline mapping is quoted", async () => {
  const { toYaml } = await import("../../src/ansible_log_viewer/web/yamlout.js");
  assert.equal(toYaml({ a: { b: "x, y", c: "[z]" } }), 'a: { b: "x, y", c: "[z]" }');
});

test("a project's own retention is written only when set", () => {
  const text = projectYaml({ name: "Site", description: "", owner: "", retention: { days: 30 },
                             repositories: [{ name: "main", kind: "path", path: "/srv" }] });
  assert.match(text, /retention: \{ days: 30 \}/);
});
