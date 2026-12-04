// The builder writes every kind of step back as its file says it, and keeps what it does not
// show (notify).

import assert from "node:assert/strict";
import test   from "node:test";

globalThis.MutationObserver = class { observe() {} };
globalThis.document = { documentElement: {}, getElementById: () => null, addEventListener() {} };
const { caseFits, stepTagFits, workflowYaml } = await import("../../antsible/web/builder.js");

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
