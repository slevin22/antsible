// The inventory page keeps its hosts in view: the read output starts folded, and opening an
// inventory always shows its hosts table, whichever landing view came before.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const WEB = new URL("../../antsible/web/", import.meta.url);
const html = readFileSync(new URL("inventory.html", WEB), "utf8");
const script = readFileSync(new URL("inventory.js", WEB), "utf8");

test("the read output starts folded", () => {
  const tag = html.match(/<details id="read-output"[^>]*>/)?.[0] ?? "";
  assert.ok(tag, "the read output panel is on the page");
  assert.doesNotMatch(tag, /\bopen\b/);
});

test("opening an inventory shows the hosts table the landing views may have hidden", () => {
  const afterLanding = script.split('page["landing-views"].hidden = page["inventories-table"].hidden = true;')[1] ?? "";
  assert.match(afterLanding.slice(0, 200), /page\.table\.hidden = false;/);
});
