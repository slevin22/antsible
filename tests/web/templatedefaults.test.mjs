// Server settings, Template defaults: how each value reads, and how many templates follow it.

import assert from "node:assert/strict";
import test   from "node:test";

import { FIELDS, followText, shown } from "../../antsible/web/templatedefaults.js";

const field = (id) => FIELDS.find((item) => item.id === id);

test("a value left empty reads as Antsible's own", () => {
  assert.equal(shown(field("forks"), undefined), "5");
  assert.equal(shown(field("time_limit"), null), "No limit");
  assert.equal(shown(field("check"), undefined), "Off");
  assert.equal(shown(field("check"), true), "On");
  assert.equal(shown(field("verbosity"), 3), "-vvv");
  assert.equal(shown(field("time_limit"), 90), "90 minutes");
});

test("the templates that follow a default are counted beside those that set their own", () => {
  assert.equal(followText(0, 0), "No templates yet.");
  assert.equal(followText(5, 1), "4 templates follow it; 1 sets its own.");
  assert.equal(followText(2, 1), "1 template follows it; 1 sets its own.");
});

test("every template default the server takes has a row", () => {
  assert.deepEqual(FIELDS.map((item) => item.id).sort(),
                   ["become", "check", "diff", "forks", "strategy", "time_limit", "verbosity"]);
});
