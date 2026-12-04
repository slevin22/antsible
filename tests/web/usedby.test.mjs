// What still uses a thing being deleted: each file to its page, grouped under what it blocks.

import assert from "node:assert/strict";
import test   from "node:test";

import { slugOf, thingAt } from "../../antsible/web/usedby.js";

test("a thing's name comes from its file or its own folder", () => {
  assert.equal(slugOf("orgs/a/projects/site/templates/show-hosts.yml"), "show-hosts");
  assert.equal(slugOf("orgs/a/projects/site/templates/web/deploy.d/template.yml"), "deploy");
  assert.equal(slugOf("orgs/a/inventories/lab/inventory.yml"), "lab");
});

test("each config file leads to the page that shows its thing", () => {
  assert.deepEqual(thingAt("orgs/a/projects/site/schedules/nightly.yml", "a"),
                   { kind: "schedule", label: "nightly", href: "schedules.html?org=a#site/nightly" });
  assert.equal(thingAt("orgs/a/projects/site/workflows/ops/release.yml").href, "launch.html#w:site/release");
  assert.equal(thingAt("orgs/a/projects/site/templates/web/deploy.d/survey.d/1.yml").href, "launch.html#site/deploy");
  assert.equal(thingAt("orgs/a/inventories/mixed/inventory.yml").href, "inventory.html#i:mixed");
  assert.equal(thingAt("orgs/a/environments/web.yml").href, "environments.html#environments/web");
  assert.equal(thingAt("orgs/a/projects/site/project.yml").kind, "project");
  // A kind with no page of its own: the file on Configurations.
  assert.deepEqual(thingAt("orgs/a/org.yml"), { kind: "file", label: "org.yml", href: "config.html#orgs%2Fa%2Forg.yml" });
});

