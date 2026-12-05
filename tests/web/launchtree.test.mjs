// The Launch table's bulk setting change in words: a changed template's line, what was asked, and what is left out.

import assert from "node:assert/strict";
import test   from "node:test";

import { SETTINGS, changeLine, changeWords, leftOut, settingRequest, waysOf } from "../../antsible/web/launchtree.js";

test("a changed template is named with its project, and the workflow it came through", () => {
  assert.equal(changeLine({ name: "Deploy", project_name: "Demo", via: [] }), "Deploy · Demo");
  assert.equal(changeLine({ name: "Deploy", project_name: "Demo" }), "Deploy · Demo");
  assert.equal(changeLine({ name: "Deploy", project_name: "Demo", via: ["Release", "Nightly"] }), "Deploy · Demo · through Release, Nightly");
});

test("what is left out is counted with its reason, worded for adding or taking away", () => {
  const reply = { unchanged: ["a", "b"], refused: [{ name: "c", error: "a shared link" }], missing: ["x"] };
  assert.deepEqual(leftOut(reply, 1), [[1, "not yours to change"], [2, "already had it"], [1, "refused (c: a shared link)"], [1, "not found"]]);
  assert.equal(leftOut(reply, 0, "remove")[1][1], "did not have it");
  assert.equal(leftOut(reply, 0, "set")[1][1], "already that");
  assert.equal(leftOut(reply, 0, "clear")[1][1], "had none");
  assert.deepEqual(leftOut({}, 0).map(([count]) => count), [0, 0, 0, 0]);
});

const setting = (key) => SETTINGS.find((item) => item.key === key);

test("lists are added to and taken from, the rest set or cleared", () => {
  assert.deepEqual(waysOf(setting("tags")).map(([way]) => way), ["add", "remove"]);
  assert.deepEqual(waysOf(setting("forks")).map(([way]) => way), ["set", "clear"]);
  assert.deepEqual(SETTINGS.map((item) => item.key), ["credentials", "inventories", "tags", "skip_tags", "ask", "forks",
                                                       "verbosity", "time_limit", "check", "diff", "become", "strategy", "inventory"]);
});

test("a chosen value becomes the request the server takes, or says what to fix", () => {
  assert.deepEqual(settingRequest(setting("forks"), "set", " 20 "), { key: "forks", action: "set", value: 20 });
  assert.deepEqual(settingRequest(setting("verbosity"), "set", "0"), { key: "verbosity", action: "set", value: 0 });
  assert.match(settingRequest(setting("forks"), "set", "501").error, /whole number from 1 to 500\.$/);
  assert.match(settingRequest(setting("forks"), "set", "2.5").error, /whole number/);
  assert.match(settingRequest(setting("forks"), "set", "none").error, /whole number/);
  assert.deepEqual(settingRequest(setting("time_limit"), "set", "None"), { key: "time_limit", action: "set", value: "none" });
  assert.match(settingRequest(setting("time_limit"), "set", "0").error, /1 to 10080, or none/);
  assert.deepEqual(settingRequest(setting("check"), "set", "yes"), { key: "check", action: "set", value: true });
  assert.deepEqual(settingRequest(setting("become"), "set", "no"), { key: "become", action: "set", value: false });
  assert.deepEqual(settingRequest(setting("tags"), "add", " web "), { key: "tags", action: "add", value: "web" });
  assert.deepEqual(settingRequest(setting("strategy"), "clear", ""), { key: "strategy", action: "clear" });
  assert.match(settingRequest(setting("tags"), "add", "  ").error, /Give a value for tags/);
});

test("a change is worded before and after it is made", () => {
  assert.deepEqual(changeWords(setting("tags"), { action: "add", value: "web" }), { now: "Add web to tags", done: "Added web to tags" });
  assert.equal(changeWords(setting("skip_tags"), { action: "remove", value: "slow" }).done, "Took slow from skipped tags");
  assert.equal(changeWords(setting("forks"), { action: "set", value: 20 }).now, "Set forks to 20");
  assert.equal(changeWords(setting("check"), { action: "set", value: true }).done, "Set check mode to yes");
  assert.equal(changeWords(setting("time_limit"), { action: "clear" }).done, "Cleared time limit");
});
