// The words the interface retired (see antsible/web/guide/conventions.md) must not come back
// as button text or anywhere else in the pages' scripts and markup.
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import test from "node:test";

const WEB = new URL("../../antsible/web/", import.meta.url);
const pages = readdirSync(WEB).filter((name) => /\.(js|html)$/.test(name));

const RETIRED = ["Review and save", "Edit the file as text", "Save this change", "Save these changes", "Back to the list"];

test("the web pages are found", () => {
  assert.ok(pages.length > 20);
});

for (const phrase of RETIRED) {
  test(`no page says "${phrase}"`, () => {
    const found = pages.filter((name) => readFileSync(new URL(name, WEB), "utf8").includes(phrase));
    assert.deepEqual(found, []);
  });
}

// A label ends in "…" only when the button opens a choice of several (New…, Columns…): anywhere
// else it suggests more options that are not there.
const CHOOSERS = new Set(["New…", "Columns…", "Link…", "Change link…", "Move it…", "Move to group…", "Add to environment…", "Add to group…", "Change a setting…"]);
const LABELS = [/<button[^>]*>([^<]*…)<\/button>/g, /rowButton\(\s*"([^"]*…)"/g, /element\(\s*"button"\s*,\s*"[^"]*"\s*,\s*"([^"]*…)"/g,
                /button\(\s*"([^"]*…)"/g, /\btext:\s*"([^"]*…)"/g];

test("only buttons that open a choice of several end in …", () => {
  const found = [];
  for (const name of pages) {
    const text = readFileSync(new URL(name, WEB), "utf8");
    for (const pattern of LABELS) {
      for (const [, label] of text.matchAll(pattern)) if (!CHOOSERS.has(label)) found.push(`${name}: ${label}`);
    }
  }
  assert.deepEqual(found, []);
});
