// The shared tree's shape, and the Launch form's values.

import assert from "node:assert/strict";
import test   from "node:test";

import { countIn, treeOf }                           from "../../antsible/web/tree.js";
import { askedValues, showVariables }                from "../../antsible/web/launchvalues.js";
import { groupsByProject }                            from "../../antsible/web/launchtree.js";

test("things go in folders by their path, with empty folders and folder data", () => {
  const root = treeOf([{ name: "a", at: ["P", "x"] }, { name: "b", at: ["P"] }, { name: "c", at: [] }],
    (item) => item.at, { folderData: (path) => ({ depth: path.length }), empty: [["P", "y", "z"]] });
  assert.deepEqual(root.items.map((item) => item.name), ["c"]);
  const p = root.folders.get("P");
  assert.equal(p.depth, 1);
  assert.deepEqual(p.items.map((item) => item.name), ["b"]);
  assert.deepEqual([...p.folders.keys()], ["y", "x"]);
  assert.deepEqual(p.folders.get("y").folders.get("z").path, ["P", "y", "z"]);
  assert.equal(countIn(root), 3);
});

test("a thing can sit in several folders", () => {
  const root = treeOf([{ name: "a" }], (item) => [[["one"], item], [["two"], { ...item, linked: true }]]);
  assert.equal(root.folders.get("one").items[0].linked, undefined);
  assert.equal(root.folders.get("two").items[0].linked, true);
});

test("variables show as YAML, with empty ones spelled out rather than left out", () => {
  assert.equal(showVariables({ a: 1, b: "x", on: true }), "a: 1\nb: x\non: true");
  assert.equal(showVariables({ list: ["p", "q"], deep: { k: "v" } }), "list:\n  - p\n  - q\ndeep: { k: v }");
  assert.equal(showVariables({ text: "", none: null, items: [], map: {} }), 'text: ""\nnone: null\nitems: []\nmap: {}');
  assert.equal(showVariables({ version: "1.0", answer: "yes" }), 'version: "1.0"\nanswer: "yes"');
});

test("a run's asked values map onto the form's names", () => {
  const asked = { limit: "web", tags: ["a"], skip_tags: [], check: true, diff: false, verbosity: 2, variables: { x: 1 } };
  assert.deepEqual(askedValues(asked), { limit: "web", tags: ["a"], skip_tags: [], check: true, diff: false, verbosity: 2, vars: { x: 1 } });
});

test("groups by project include parents, links and made groups, sorted", () => {
  const found = groupsByProject([{ project: "p", group: ["a", "b"], also_in: [["c"]] }], [{ project: "p", groups: ["a", "d"] }]);
  assert.deepEqual(found.get("p").map((path) => path.join("/")), ["a", "a/b", "a/d", "c"]);
});

import { dateText, plural } from "../../antsible/web/format.js";

test("counts take their word's plural", () => {
  assert.equal(plural(1, "host"), "1 host");
  assert.equal(plural(0, "host"), "0 hosts");
  assert.equal(plural(2, "inventory", "inventories"), "2 inventories");
});

test("a missing time reads as never, or as given", () => {
  assert.equal(dateText(""), "never");
  assert.equal(dateText(null, "day", "not yet"), "not yet");
});

test("dates carry their year only when it is not this one", () => {
  const thisYear = new Date().getFullYear();
  assert.ok(!dateText(`${thisYear}-06-03T10:00:00Z`).includes(String(thisYear)));
  assert.ok(dateText("2001-06-03T10:00:00Z").includes("2001"));
  assert.equal(dateText(Date.parse("2001-06-03T10:00:00Z") / 1000), dateText("2001-06-03T10:00:00Z"));
});

import { environmentYaml } from "../../antsible/web/envtab.js";

test("an environment's file keeps its fields and takes changes", () => {
  const environment = { name: "Tools", description: "", ansible: "2.21", base: "python:3.12-slim",
                        collections: ["community.general"], python: { boto3: "1.35.0" }, system: [], keep_conflicts: [] };
  const pinned = environmentYaml(environment, { python: { botocore: "1.35.8", boto3: null } });
  assert.match(pinned, /^name: Tools\n/);
  assert.match(pinned, /python: \{ botocore: 1\.35\.8 \}\n/);
  assert.doesNotMatch(pinned, /boto3/);
  assert.match(environmentYaml(environment, { keep_conflicts: ["urllib3", "urllib3"] }), /keep_conflicts:\n  - urllib3\n/);
});

import { secretLookingNames } from "../../antsible/web/launchvalues.js";

test("launch variables named like secrets are noticed, as the redactor reads names", () => {
  assert.deepEqual(secretLookingNames("api_token: abc\nport: 22\ndbPassword: x\npassword_file: /f"),
                   ["api_token", "dbPassword"]);
  assert.deepEqual(secretLookingNames("release: v7"), []);
});

test("only top-level names count: not nested keys, list items or comments", () => {
  assert.deepEqual(secretLookingNames("app:\n  password: x\n- token\n# secret: old\n\"db_password\": y"),
                   ["db_password"]);
});
