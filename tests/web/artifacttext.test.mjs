// The Artifacts page's counts, and what removing a version says about the templates using it.

import assert from "node:assert/strict";
import test   from "node:test";

import { countText, removeWords, userNames } from "../../antsible/web/artifacttext.js";

test("the count names artifacts and versions", () => {
  const versions = (count) => Array.from({ length: count }, (_, index) => ({ version: `1.${index}` }));
  assert.equal(countText([{ versions: versions(8) }]), "1 artifact, 8 versions");
  assert.equal(countText([{ versions: versions(1) }, { versions: versions(2) }]), "2 artifacts, 3 versions");
  assert.equal(countText([]), "0 artifacts, 0 versions");
});

test("templates are listed as people say them", () => {
  const row = (...names) => ({ used_by: names.map((name) => ({ name })) });
  assert.equal(userNames(row()), "");
  assert.equal(userNames(row("Deploy")), "Deploy");
  assert.equal(userNames(row("Deploy", "Backup")), "Deploy and Backup");
  assert.equal(userNames(row("A", "B", "C")), "A, B and C");
});

test("removing a version names the templates that use it when known", () => {
  const used = { used_by: [{ name: "Deploy" }] };
  assert.equal(removeWords([used], false), "Deploy uses it. Runs that ask for this version will fail. This cannot be undone.");
  assert.equal(removeWords([{}], false), "Runs that ask for this version will fail. This cannot be undone.");
  assert.match(removeWords([used, { used_by: [{ name: "Deploy" }, { name: "Check" }] }], false), /^Deploy and Check use these\. /);
  assert.match(removeWords([used], true), /links stop working/);
});
