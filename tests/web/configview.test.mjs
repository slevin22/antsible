// Tests for the Config page's decisions.

import assert from "node:assert/strict";
import test   from "node:test";

import { groupFiles, shortName, yamlParts } from "../../src/ansible_log_viewer/web/configview.js";

const kinds = (line) => yamlParts(line).map(({ text, kind }) => `${kind}:${text}`);

test("files group as instance, organization, then each project", () => {
  const groups = groupFiles([
    { path: "instance.yml", kind: "instance" },
    { path: "orgs/web/org.yml", kind: "organization" },
    { path: "orgs/web/projects/site/project.yml", kind: "project" },
    { path: "orgs/web/projects/site/templates/deploy.yml", kind: "not used yet" },
  ]);
  assert.deepEqual(groups.map((group) => [group.name, group.files.length]),
                   [["Instance", 1], ["Organization", 1], ["Project site", 2]]);
  assert.equal(shortName("orgs/web/projects/site/templates/deploy.yml"), "templates/deploy.yml");
  assert.equal(shortName("orgs/web/org.yml"), "org.yml");
});

test("a YAML line splits into keys, values and comments", () => {
  assert.deepEqual(kinds("  - to: team:web-ops  # the operators"),
                   ["plain:  - ", "key:to", "plain::", "plain: team:web-ops  ", "comment:# the operators"]);
  assert.deepEqual(kinds("paused: false"), ["key:paused", "plain::", "plain: ", "literal:false"]);
  assert.deepEqual(kinds('name: "Web # team"'), ["key:name", "plain::", "plain: ", 'text:"Web # team"']);
  assert.deepEqual(kinds('x: { run: a, n: 3, r: "{{ workflow.r }}" }'),
                   ["key:x", "plain::", "plain: ", "punct:{", "plain: ", "key:run", "plain:: a", "punct:,",
                    "plain: ", "key:n", "plain:: ", "literal:3", "punct:,", "plain: ", "key:r", "plain:: ",
                    'text:"', "template:{{ workflow.r }}", 'text:"', "plain: ", "punct:}"]);
  assert.deepEqual(kinds("# only a comment"), ["comment:# only a comment"]);
});

test("leading spaces become indent steps that can show guides", async () => {
  const { withGuides, yamlParts } = await import("../../src/ansible_log_viewer/web/configview.js");
  const parts = withGuides(yamlParts("    run: x"));
  assert.deepEqual(parts.map((part) => `${part.kind}:${part.text}`).slice(0, 3), ["guide:  ", "guide:  ", "key:run"]);
  assert.equal(parts.map((part) => part.text).join(""), "    run: x");
});
