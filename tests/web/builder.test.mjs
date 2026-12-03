// The builder writes every kind of step back as its file says it, and keeps what it does not
// show (notify).

import assert from "node:assert/strict";
import test   from "node:test";

globalThis.MutationObserver = class { observe() {} };
globalThis.document = { documentElement: {}, getElementById: () => null, addEventListener() {} };
const { workflowYaml } = await import("../../src/ansible_log_viewer/web/builder.js");

const step = (name, action, extra = {}) => ({ name, action, target: "", after: {}, join: "all", when: "",
                                               cases: [], values: {}, answers: {}, ...extra });

test("approvals, emails, webhooks and notify survive a save", () => {
  const text = workflowYaml({
    name: "Release", description: "", survey: [], presets: [], layout: {}, notes: [],
    notify: { when: "fixed", to: ["team:ops"] },
    steps: [
      step("ask", "approve", { approvers: ["team:leads"], message: "Go?", wait: 30, when_late: "wait" }),
      step("tell", "email", { after: { ask: "succeeded" }, call: { to: ["ops@example.com"], subject: "Done {{ workflow.release }}" } }),
      step("hook", "webhook", { call: { url: "https://hooks.example.com/x", key: "hook-token" } }),
    ],
  });
  for (const line of ["  ask:\n    approve: [team:leads]\n    message: \"Go?\"\n    wait: 30\n    when_late: wait\n",
                      "  tell:\n    email:\n      to: [ops@example.com]\n      subject: \"Done {{ workflow.release }}\"\n    after: ask\n",
                      "  hook:\n    webhook: { url: https://hooks.example.com/x, key: hook-token }\n",
                      "notify:\n  when: fixed\n  to: [team:ops]\n"]) {
    assert.ok(text.includes(line), `missing:\n${line}`);
  }
});
