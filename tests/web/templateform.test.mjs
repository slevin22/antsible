// The template form's file text, and how typed variable values are read.

import assert from "node:assert/strict";
import test   from "node:test";

import { defaultWords, leaveOutDefaults, numberProblem, readValue, showValue, templateYaml } from "../../antsible/web/templateform.js";
import { questionYaml, surveyProblem, TYPES }        from "../../antsible/web/surveyeditor.js";
import { presetsProblem, tagFits }            from "../../antsible/web/preseteditor.js";

const BASE = {
  name: "Deploy web", description: "", playbook: "site.yml", repository: "main", inventory: "hosts.ini",
  forks: null, become: null, credentials: [], ask: [], allow_vars: [], survey: [], presets: [],
  defaults: { limit: "", tags: [], skip_tags: [], check: null, diff: null, verbosity: null, vars: {} },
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
                     forks: null, become: null, credentials: [], ask: [], allow_vars: [], survey: [], presets: [], strategy: "free",
                     defaults: { limit: "", tags: [], skip_tags: [], check: null, diff: null, verbosity: null, vars: {} } };
  assert.match(templateYaml(template), /^strategy: free$/m);
  assert.doesNotMatch(templateYaml({ ...template, strategy: "" }), /strategy/);
});

test("a number box that holds something the server would refuse is named in a sentence", () => {
  assert.equal(numberProblem({}), "");
  assert.equal(numberProblem({ forks: "", time_limit: "90" }), "");
  assert.equal(numberProblem({ forks: "0" }), "Forks: At least 1");
  assert.equal(numberProblem({ forks: "501" }), "Forks: At most 500");
  assert.equal(numberProblem({ forks: "5", time_limit: "20000" }), "Time limit: At most 10080");
  assert.equal(numberProblem({ time_limit: "e" }), "Time limit: A whole number");
});

test("a tag chip is accepted only when it is a tag the server accepts", () => {
  assert.equal(tagFits("deploy:web-2.0"), true);
  assert.equal(typeof tagFits("two words"), "string");
  assert.equal(typeof tagFits(""), "string");
});

test("a survey or preset number that was wrong stops the save, naming the question", () => {
  const question = { name: "port", label: "Port", type: "whole number", options: null, source: null, invalid: { min: "Smallest: A whole number" } };
  assert.equal(surveyProblem([question]), "“Port”: Smallest: A whole number");
  assert.equal(surveyProblem([{ ...question, invalid: {}, min: 10, max: 2 }]), "“Port”: Smallest is larger than Largest.");
  assert.equal(surveyProblem([{ ...question, invalid: {} }]), "");
  const preset = { slug: "night", label: "Night", invalid: { port: "Port: A whole number" } };
  assert.equal(presetsProblem([preset]), "“Night”: Port: A whole number");
  assert.equal(presetsProblem([{ ...preset, invalid: {} }]), "");
});

test("settings left out of the file are not written, so they follow the server's defaults", () => {
  // As the server lists it: forks and check resolved from the defaults, but only diff in the file.
  const listed = { ...structuredClone(BASE), forks: 10, become: false, strategy: "free", time_limit: 60,
                   defaults: { ...BASE.defaults, check: true, diff: false, verbosity: 0 } };
  const draft = leaveOutDefaults(listed, ["diff"]);
  assert.equal(draft.forks, null);
  assert.equal(draft.defaults.check, null);
  assert.equal(templateYaml(draft), "name: Deploy web\nplaybook: site.yml\ninventory: hosts.ini\ndiff: false\n");
});

test("a setting the person sets is written, even when it says what the default would", () => {
  const text = templateYaml({ ...BASE, forks: 5, become: false, defaults: { ...BASE.defaults, check: false, verbosity: 0 } });
  assert.match(text, /^forks: 5$/m);
  assert.match(text, /^check: false$/m);
  assert.match(text, /^verbosity: 0$/m);
  assert.match(text, /^become: false$/m);
});

test("an empty setting's placeholder says what it follows", () => {
  assert.equal(defaultWords("forks", { forks: { value: 10, server: true } }), "Server default: 10");
  assert.equal(defaultWords("forks", null), "Default: 5");
  assert.equal(defaultWords("check", { check: { value: true, server: true } }), "Server default: On");
  assert.equal(defaultWords("time_limit", { time_limit: { value: null, server: false } }), "Default: None");
  assert.equal(defaultWords("verbosity", { verbosity: { value: 2, server: true } }), "Server default: -vv");
});

test("a template's own no time limit reads back as none and is written as none", () => {
  const listed = { ...structuredClone(BASE), time_limit: null };
  const draft = leaveOutDefaults(listed, ["time_limit"]);
  assert.equal(draft.time_limit, "none");
  assert.match(templateYaml(draft), /^time_limit: none$/m);
  assert.equal(leaveOutDefaults({ ...structuredClone(BASE), time_limit: null }, []).time_limit, null);
});

test("a yes or no question is written with its default only when it has one", () => {
  const base = { name: "go", label: "go", help: "", type: "yes or no", required: false, required_when: {}, min: null, max: null, pattern: "", options: null, source: null };
  assert.deepEqual(questionYaml({ ...base, default: null }), { type: "yes or no" });
  assert.deepEqual(questionYaml({ ...base, default: true }), { type: "yes or no", default: true });
  assert.deepEqual(questionYaml({ ...base, default: false }), { type: "yes or no", default: false });
  assert.equal(surveyProblem([base]), "");
  assert.ok(TYPES.some(([type]) => type === "yes or no"));
});
