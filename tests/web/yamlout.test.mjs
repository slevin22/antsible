// Writing YAML for files the GUI saves.

import assert from "node:assert/strict";
import test   from "node:test";

import { toYaml } from "../../src/ansible_log_viewer/web/yamlout.js";

test("mappings nest, short ones inline, empty values are left out", () => {
  const text = toYaml({ name: "Release", description: "", steps: {
    first: { run: "deploy-web", limit: "web" },
    second: { run: "deploy-web", after: { first: "failed" }, answers: {} },
  } });
  assert.equal(text, [
    "name: Release",
    "steps:",
    "  first: { run: deploy-web, limit: web }",
    "  second:",
    "    run: deploy-web",
    "    after: { first: failed }",
  ].join("\n"));
});

test("text is quoted only when YAML would misread it", () => {
  const text = toYaml({ a: "yes", b: "{{ workflow.x }}", c: "10", d: "plain text", e: 3, f: true, g: "x: y" });
  assert.equal(text, 'a: "yes"\nb: "{{ workflow.x }}"\nc: "10"\nd: plain text\ne: 3\nf: true\ng: "x: y"');
});
