// The template form's file text, and how typed variable values are read.

import assert from "node:assert/strict";
import test   from "node:test";

import { readValue, showValue, templateYaml } from "../../antsible/web/templateform.js";
import { questionYaml, surveyProblem }        from "../../antsible/web/surveyeditor.js";

const BASE = {
  name: "Deploy web", description: "", playbook: "site.yml", repository: "main", inventory: "hosts.ini",
  forks: 5, become: false, credentials: [], ask: [], allow_vars: [], survey: [], presets: [],
  defaults: { limit: "", tags: [], skip_tags: [], check: false, diff: false, verbosity: 0, vars: {} },
};

test("a plain template writes only what differs from the defaults", () => {
  assert.equal(templateYaml(BASE), "name: Deploy web\nplaybook: site.yml\ninventory: hosts.ini\n");
});

test("pieces kept in survey.d are left out of the template's own file", () => {
  const question = { name: "env", label: "Environment", type: "choice", options: ["a", "b"], help: "", default: null,
                     required: true, required_when: {}, min: null, max: null, pattern: "", source: null };
  const other = { ...question, name: "size", label: "size", type: "whole number", options: null, required: false, min: 1 };
  const text = templateYaml({ ...BASE, survey: [question, other] }, { survey: new Set(["env"]), presets: new Set() });
  assert.match(text, /size:/);
  assert.doesNotMatch(text, /env:/);
});

test("worked-out options keep their source", () => {
  const source = { from: "inventory", group: "web" };
  assert.deepEqual(questionYaml({ name: "host", label: "host", type: "choice", options: ["x"], source }).options, source);
});

test("survey problems are found", () => {
  assert.match(surveyProblem([{ name: "1bad", type: "text" }]), /not a variable/);
  assert.match(surveyProblem([{ name: "a", type: "choice", options: [] }]), /needs options/);
  assert.equal(surveyProblem([{ name: "a", type: "text" }]), "");
});

test("typed values are read as what they look like", () => {
  assert.equal(readValue("true"), true);
  assert.equal(readValue("8080"), 8080);
  assert.deepEqual(readValue('["a", "b"]'), ["a", "b"]);
  assert.equal(readValue("hello"), "hello");
  assert.equal(showValue({ a: 1 }), '{"a":1}');
});

test("a template made from a playbook is named after it", async () => {
  const { namesFromPlaybook } = await import("../../antsible/web/templateform.js");
  assert.deepEqual(namesFromPlaybook("playbooks/patch-servers.yml"), { name: "Patch servers", slug: "patch-servers" });
  assert.deepEqual(namesFromPlaybook("site.yaml"), { name: "Site", slug: "site" });
  assert.deepEqual(namesFromPlaybook("site.yml", "Check the homelab"), { name: "Check the homelab", slug: "check_the_homelab" });
  assert.deepEqual(namesFromPlaybook("Update_All.yml"), { name: "Update All", slug: "update_all" });
});


test("a template's strategy is written only when one is chosen", async () => {
  const { templateYaml } = await import("../../antsible/web/templateform.js");
  const template = { name: "Setup", description: "", playbook: "site.yml", repository: "", inventory: "", inventories: ["lab"],
                     forks: 5, become: false, credentials: [], ask: [], allow_vars: [], survey: [], presets: [], strategy: "free",
                     defaults: { limit: "", tags: [], skip_tags: [], check: false, diff: false, verbosity: 0, vars: {} } };
  assert.match(templateYaml(template), /^strategy: free$/m);
  assert.doesNotMatch(templateYaml({ ...template, strategy: "" }), /strategy/);
});
