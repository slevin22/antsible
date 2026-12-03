// Writing YAML for files the GUI saves.

import assert from "node:assert/strict";
import test   from "node:test";

import { toYaml } from "../../antsible/web/yamlout.js";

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

test("text over several lines is written as a block", () => {
  assert.equal(toYaml({ files: { config: "a = 1\nb = 2\n" } }), "files:\n  config: |\n    a = 1\n    b = 2");
  assert.equal(toYaml({ text: "one\n\ntwo" }), "text: |-\n  one\n  \n  two");
  assert.equal(toYaml({ text: " lead\nx" }), 'text: " lead\\nx"');
});

test("addresses and versions stay plain, numbers in text are quoted", () => {
  assert.equal(toYaml({ host: "10.1.0.11", version: "9.5.0", port: "8080", half: "1.5" }),
               'host: 10.1.0.11\nversion: 9.5.0\nport: "8080"\nhalf: "1.5"');
});

test("lists are written one item a line, never in brackets", () => {
  const text = toYaml({
    members: ["pam:sam", "pam:pat"],
    teams: { "web-ops": ["pam:sam"] },
    grants: [{ to: "team:web-ops", can: "run", on: ["projects", "templates"] }, { to: "everyone", can: "view", on: "projects" }],
    layout: { deploy: [100, 200] },
    hosts: [{}],
  });
  assert.equal(text, [
    "members:",
    "  - pam:sam",
    "  - pam:pat",
    "teams:",
    "  web-ops:",
    "    - pam:sam",
    "grants:",
    "  - to: team:web-ops",
    "    can: run",
    "    on:",
    "      - projects",
    "      - templates",
    "  - { to: everyone, can: view, on: projects }",
    "layout:",
    "  deploy:",
    "    - 100",
    "    - 200",
    "hosts:",
    "  - {}",
  ].join("\n"));
  assert.ok(!/\[/.test(text));
});
