// The Launch table's bulk credential change in words: a changed template's line, and what is left out.

import assert from "node:assert/strict";
import test   from "node:test";

import { changeLine, leftOut } from "../../antsible/web/launchtree.js";

test("a changed template is named with its project, and the workflow it came through", () => {
  assert.equal(changeLine({ name: "Deploy", project_name: "Demo", via: [] }), "Deploy · Demo");
  assert.equal(changeLine({ name: "Deploy", project_name: "Demo" }), "Deploy · Demo");
  assert.equal(changeLine({ name: "Deploy", project_name: "Demo", via: ["Release", "Nightly"] }), "Deploy · Demo · through Release, Nightly");
});

test("what is left out is counted with its reason, worded for adding or taking away", () => {
  const reply = { unchanged: ["a", "b"], refused: [{ name: "c", error: "a shared link" }], missing: ["x"] };
  assert.deepEqual(leftOut(reply, 1), [[1, "not yours to change"], [2, "already had it"], [1, "refused (c: a shared link)"], [1, "not found"]]);
  assert.equal(leftOut(reply, 0, false)[1][1], "did not have it");
  assert.deepEqual(leftOut({}, 0).map(([count]) => count), [0, 0, 0, 0]);
});
