// The config reference beside the code editor: the settings read from the Guide's tables, and
// where in the YAML the cursor is, so the settings that fit there are offered.

import assert from "node:assert/strict";
import test   from "node:test";
import { readFileSync } from "node:fs";

import {
  contextAt, entryEnd, keyAt, keysAt, keysBeside, parseReference, readLine, referenceKindOf,
  settingText, settingsFor, shortOf, tokensOf, typedKey,
} from "../../antsible/web/reference.js";

const page     = readFileSync(new URL("../../antsible/web/guide/config-reference.md", import.meta.url), "utf8");
const sections = parseReference(page);
const kind     = (name) => settingsFor(name, sections);
const at       = (text, line, column = 0) => {
  const lines = text.split("\n");
  return contextAt((number) => lines[number - 1], line, column);
};
const names    = (settings, context) => keysAt(settings, context).map((entry) => entry.key);

test("every kind with a section is found, and Ansible's own files have none", () => {
  assert.equal(referenceKindOf("instance.yml"), "instance");
  assert.equal(referenceKindOf("orgs/web/inventories/dc/inventory.yml", "sources:\n"), "inventory-sources");
  assert.equal(referenceKindOf("orgs/web/projects/site/templates/deploy.d/survey.d/10-ticket.yml"), "survey-question");
  assert.equal(referenceKindOf("orgs/web/projects/site/workflows/release.d/steps.d/check.yml"), "step");
  assert.equal(referenceKindOf("orgs/web/inventories/dc/hosts/hosts.yml"), "");
  for (const name of ["instance", "organization", "credentials", "credential", "credential-type", "library", "environment",
                      "inventory", "inventory-read", "project", "template", "workflow", "schedule", "preferences",
                      "survey-question", "preset", "step"]) {
    const settings = kind(name);
    assert.ok(settings, name);
    assert.ok(settings.keys.length > 1, name);
    assert.ok(sections.has(settings.section), name);
  }
  assert.equal(kind("hosts"), null);
});

test("a row's columns are read, with the Guide's own anchors and row numbers", () => {
  const forks = keyAt(kind("template"), [], "forks");
  assert.equal(forks.type, "whole number");
  assert.equal(forks.required, "no");
  assert.equal(forks.values, "1 to 500");
  assert.equal(forks.default, "5");
  assert.match(forks.description, /^Hosts worked on at once/);
  assert.equal(forks.section, "templates-name-yml");
  assert.equal(sections.get("templates-name-yml").tables[0][forks.row].names[0], "forks");
  const playbook = keyAt(kind("template"), [], "playbook");
  assert.equal(playbook.required, "yes");
  assert.equal(shortOf("One sentence. Another."), "One sentence.");
});

test("paths become tokens: lists and named mappings", () => {
  assert.deepEqual(tokensOf("sources[].files"), ["sources", "[]", "files"]);
  assert.deepEqual(tokensOf("fields.<f>.label"), ["fields", "*", "label"]);
});

test("the settings that go at each level", () => {
  const inventory = kind("inventory");
  assert.ok(names(inventory, []).includes("sources"));
  assert.ok(!names(inventory, []).includes("files"));
  assert.deepEqual(names(inventory, ["sources", "[]"]), ["name", "files", "project", "repository", "path", "inventory", "limit", "rules"]);
  assert.deepEqual(names(inventory, ["source"]), ["project", "repository", "path"]);
  // A setting named only by what is inside it is offered as a mapping.
  const retention = keyAt(kind("instance"), [], "retention");
  assert.equal(retention.type, "mapping");
  assert.deepEqual(names(kind("instance"), ["retention"]), ["runs", "activity"]);
  assert.deepEqual(names(kind("instance"), ["retention", "runs"]), ["days", "keep"]);
  // Any name in a named mapping.
  assert.ok(names(kind("credential-type"), ["fields", "token"]).includes("secret"));
  assert.deepEqual(names(kind("credential-type"), ["fields"]), []);
  // Several settings on one row each count.
  assert.ok(names(kind("schedule"), []).includes("skip_tags"));
  // Tables from other sections, under their own place.
  assert.ok(names(kind("template"), ["survey", "ticket"]).includes("required_when"));
  assert.ok(names(kind("template"), ["survey", "ticket", "options"]).includes("git"));
  assert.ok(names(kind("workflow"), ["steps", "deploy"]).includes("approve"));
  assert.deepEqual(names(kind("workflow"), ["notify"]), ["when", "to"]);
  assert.ok(names(kind("credentials"), ["credentials", "deploy-ssh"]).includes("stored"));
  assert.ok(names(kind("credential"), []).includes("kind"));
  assert.ok(names(kind("project"), ["repositories", "docs"]).includes("git"));
  // A schedule reading an inventory: read, not run, and no launch values.
  const reads = names(kind("inventory-read"), []);
  assert.ok(reads.includes("read") && reads.includes("every") && !reads.includes("run") && !reads.includes("check"));
  // Unknown places have nothing.
  assert.deepEqual(names(kind("template"), ["vars"]), []);
  assert.equal(keyAt(kind("template"), ["vars"], "name"), null);
});

const INVENTORY = `name: Several
sources:
  - name: Racks
    files: racks

  - name: Site
    project: site
source:
  path: x.yml
combine:
- one
- two
`;

test("where the cursor is: top level, list items and mappings", () => {
  assert.deepEqual(at(INVENTORY, 1).path, []);
  assert.deepEqual(at(INVENTORY, 3).path, ["sources", "[]"]);
  assert.equal(at(INVENTORY, 3).column, 4);
  assert.equal(at(INVENTORY, 3).item, 2);
  assert.deepEqual(at(INVENTORY, 4).path, ["sources", "[]"]);
  assert.equal(at(INVENTORY, 4).item, 2);
  // A blank line: the cursor's column says the level.
  assert.deepEqual(at(INVENTORY, 5, 4).path, ["sources", "[]"]);
  assert.deepEqual(at(INVENTORY, 5, 0).path, []);
  assert.deepEqual(at(INVENTORY, 7).path, ["sources", "[]"]);
  assert.deepEqual(at(INVENTORY, 9).path, ["source"]);
  assert.deepEqual(at(INVENTORY, 8).path, []);
  // A list written at its key's own indent.
  assert.deepEqual(at(INVENTORY, 11).path, ["combine", "[]"]);
  // Deeper mappings, and a list item holding a mapping that holds a list.
  assert.deepEqual(at("retention:\n  runs:\n    days: 3\n", 3).path, ["retention", "runs"]);
  assert.deepEqual(at("a:\n  - b:\n      - c: 1\n        d: 2\n", 4).path, ["a", "[]", "b", "[]"]);
  // Inside a value, not a mapping.
  assert.equal(at("description: |\n  some text\n", 2), null);
  assert.equal(at("name: x\n  oops: 1\n", 2), null);
  // Comments and blank lines are passed over.
  assert.deepEqual(at("survey:\n  # the ticket\n  ticket:\n\n    type: text\n", 5).path, ["survey", "ticket"]);
});

test("a YAML line is read for its key, its item and its indent", () => {
  assert.deepEqual(readLine("  - name: Racks"), { indent: 2, dash: true, content: 4, key: "name", empty: false, bare: false });
  assert.equal(readLine("sources:   # where from").empty, true);
  assert.equal(readLine("  - pam:sam").key, null);
  assert.equal(readLine('"quoted key": 1').key, "quoted key");
  assert.equal(readLine("   "), null);
  assert.equal(readLine("# note"), null);
  assert.equal(readLine("  - ").bare, true);
});

test("the keys already set beside a line, within its mapping or list item", () => {
  const lines = INVENTORY.split("\n");
  const lineAt = (number) => lines[number - 1];
  const beside = (line, column = 0) => [...keysBeside(lineAt, lines.length, line, contextAt(lineAt, line, column)).keys()];
  assert.deepEqual(beside(4), ["files", "name"]);
  assert.deepEqual(beside(7), ["project", "name"]);
  assert.deepEqual(beside(1), ["name", "sources", "source", "combine"]);
  assert.deepEqual(beside(9), ["path"]);
});

test("a new setting goes after everything inside the one the cursor is on", () => {
  const lines = INVENTORY.split("\n");
  const lineAt = (number) => lines[number - 1];
  assert.equal(entryEnd(lineAt, lines.length, 2, 0), 7);
  assert.equal(entryEnd(lineAt, lines.length, 3, 4), 3);
  assert.equal(entryEnd(lineAt, lines.length, 4, 4), 4);
  assert.equal(entryEnd(lineAt, lines.length, 10, 0), 12);
  assert.equal(entryEnd(lineAt, lines.length, 1, 0), 1);
});

test("a new setting is written with its default, or opened as a mapping or list", () => {
  const template = kind("template");
  assert.deepEqual(settingText(keyAt(template, [], "forks"), 0), { text: "forks: 5", select: [7, 8] });
  assert.deepEqual(settingText(keyAt(template, [], "check"), 2), { text: "check: false", select: [7, 12] });
  assert.deepEqual(settingText(keyAt(template, [], "strategy"), 0), { text: "strategy: ", select: null });
  assert.deepEqual(settingText(keyAt(template, [], "vars"), 0), { text: "vars:\n  ", select: null });
  assert.deepEqual(settingText(keyAt(kind("inventory"), [], "sources"), 2), { text: "sources:\n    - ", select: null });
  assert.deepEqual(settingText(keyAt(kind("workflow"), ["steps", "go"], "when_late"), 4), { text: "when_late: deny", select: [11, 15] });
});

test("a key being typed at the start of a line", () => {
  assert.deepEqual(typedKey("  sou", 5), { word: "sou", from: 2 });
  assert.deepEqual(typedKey("  - na", 6), { word: "na", from: 4 });
  assert.equal(typedKey("name: x", 7), null);
  assert.equal(typedKey("  sou rest", 5), null);
});
