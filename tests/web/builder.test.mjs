// The builder writes every kind of step back as its file says it, and keeps what it does not
// show (notify).

import assert from "node:assert/strict";
import test   from "node:test";

globalThis.MutationObserver = class { observe() {} };
globalThis.document = { documentElement: {}, getElementById: () => null, addEventListener() {} };
const { caseFits, dependentsOf, stepTagFits, unusedQuestions, withStepBefore, withoutStep, workflowYaml } = await import("../../antsible/web/builder.js");

const step = (name, action, extra = {}) => ({ name, action, target: "", after: {}, join: "all", when: "",
                                               cases: [], values: {}, answers: {}, ...extra });

test("approvals, emails, webhooks and notify survive a save", () => {
  const text = workflowYaml({
    name: "Release", description: "", survey: [], presets: [], layout: {}, notes: [],
    notify: { when: "fixed", to: ["team:ops"] },
    steps: [
      step("ask", "approve", { approvers: ["team:leads"], message: "Go?", wait: 30, when_late: "wait" }),
      step("tell", "email", { after: { ask: "succeeded" }, call: { to: ["ops@example.com"], subject: "Done {{ workflow.release }}" } }),
      step("hook", "webhook", { call: { url: "https://hooks.example.com/x", credential: "hook-token" } }),
    ],
  });
  for (const line of ["  ask:\n    approve:\n      - team:leads\n    message: \"Go?\"\n    wait: 30\n    when_late: wait\n",
                      "  tell:\n    email:\n      to:\n        - ops@example.com\n      subject: \"Done {{ workflow.release }}\"\n    after: ask\n",
                      "  hook:\n    webhook: { url: https://hooks.example.com/x, credential: hook-token }\n",
                      "notify:\n  when: fixed\n  to:\n    - team:ops\n"]) {
    assert.ok(text.includes(line), `missing:\n${line}`);
  }
});

test("a switch case must be a plain word, and never default", () => {
  assert.equal(caseFits("staging"), true);
  assert.equal(caseFits("eu-west.1"), true);
  assert.equal(typeof caseFits("default"), "string");
  assert.equal(typeof caseFits("two words"), "string");
});

test("a step's tag may be a tag or one of the workflow's answers", () => {
  assert.equal(stepTagFits("deploy"), true);
  assert.equal(stepTagFits("{{ workflow.tag }}"), true);
  assert.equal(typeof stepTagFits("{{ steps.a.state }}"), "string");
});

test("removing a step names its dependents and can pass on what it waited for", () => {
  const steps = () => [step("pull", "sync"), step("db", "run", { after: { pull: "succeeded" } }),
                       step("cleanup", "run", { after: { db: "failed" } }),
                       step("tell", "run", { after: { db: "succeeded", pull: "finished" } })];
  assert.deepEqual(dependentsOf(steps(), "db"), [
    { name: "cleanup", wanted: "failed", others: [] },
    { name: "tell", wanted: "succeeded", others: ["pull"] },
  ]);
  const plain = withoutStep(steps(), "db");
  assert.deepEqual(plain.map((item) => item.after), [{}, {}, { pull: "finished" }]);
  const passed = withoutStep(steps(), "db", true);
  assert.deepEqual(passed.find((item) => item.name === "cleanup").after, { pull: "succeeded" });
  // A step's own wait for the same step is kept, not replaced.
  assert.deepEqual(passed.find((item) => item.name === "tell").after, { pull: "finished" });
});

test("a step added before another takes over what it waited for", () => {
  const steps = [step("pull", "sync"), step("db", "run", { after: { pull: "succeeded", seed: "failed" }, join: "any" }),
                 step("tell", "run", { after: { db: "succeeded" } })];
  const out = withStepBefore(steps, "db", step("step-4", "run"));
  assert.deepEqual(out.map((item) => item.name), ["pull", "step-4", "db", "tell"]);
  const added = out.find((item) => item.name === "step-4");
  assert.deepEqual(added.after, { pull: "succeeded", seed: "failed" });
  assert.equal(added.join, "any");
  const db = out.find((item) => item.name === "db");
  assert.deepEqual(db.after, { "step-4": "succeeded" });
  assert.equal(db.join, "all");
  // What waited for the chosen step still does; a first step gives its new one nothing to wait for.
  assert.deepEqual(out.find((item) => item.name === "tell").after, { db: "succeeded" });
  assert.deepEqual(withStepBefore([step("a", "run")], "a", step("b", "run")).map((item) => item.after), [{}, { b: "succeeded" }]);
});

test("a survey question no step reads is unused", () => {
  const survey = [{ name: "should_fail" }, { name: "env" }, { name: "note" }, { name: "" }];
  const steps = [step("a", "run", { values: { vars: { should_fail: "{{ workflow.should_fail }}" } } }),
                 step("b", "switch", { target: "workflow.env" }), step("c", "run", { answers: { x: "{{ workflow.note_long }}" } })];
  assert.deepEqual(unusedQuestions(survey, steps), ["note"]);
});
