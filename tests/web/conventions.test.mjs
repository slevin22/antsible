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
