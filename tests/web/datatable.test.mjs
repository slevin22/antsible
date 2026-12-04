// The table engine's ordering and search.

import assert from "node:assert/strict";
import test   from "node:test";

import { compare, plainText, searched } from "../../antsible/web/datatable.js";

test("values sort with numbers inside them in order", () => {
  assert.ok(compare("web2", "web10") < 0);
  assert.ok(compare(3, 12) < 0);
  assert.equal(plainText(["a", "b"]), "a, b");
  assert.equal(plainText(null), "");
});

test("a search keeps rows holding every word, in any column", () => {
  const rows = [{ name: "web1", groups: ["prod", "web"] }, { name: "db1", groups: ["prod"] }];
  const columns = [{ value: (row) => row.name }, { value: (row) => row.groups }];
  assert.deepEqual(searched(rows, columns, "prod web").map((row) => row.name), ["web1"]);
  assert.equal(searched(rows, columns, "").length, 2);
});

// Ticking rows: the header's box, ticks kept across new rows, rows that go or cannot be ticked.
import { keepTicked, rowsAsText, tickShown, tickState } from "../../antsible/web/datatable.js";

const key = (row) => row.id;
const able = (row) => !row.locked;
const ticks = (map) => [...map.keys()].sort();

test("the header's box ticks every row shown, and only those", () => {
  const rows  = [{ id: "a", kind: "x" }, { id: "b", kind: "y" }, { id: "c", kind: "x" }];
  const shown = rows.filter((row) => row.kind === "x");
  let ticked = tickShown(new Map(), shown, key, able);
  assert.deepEqual(ticks(ticked), ["a", "c"]);
  assert.equal(tickState(ticked, shown, key, able), "all");
  assert.equal(tickState(ticked, rows, key, able), "some");
  // A tick on a row the filter hides stays when the shown ones are unticked.
  ticked.set("b", rows[1]);
  ticked = tickShown(ticked, shown, key, able);
  assert.deepEqual(ticks(ticked), ["b"]);
  assert.equal(tickState(ticked, shown, key, able), "none");
});

test("ticks are kept on the rows' new versions, and rows that went drop out", () => {
  const ticked = new Map([["a", { id: "a", n: 1 }], ["b", { id: "b" }]]);
  const kept = keepTicked(ticked, [{ id: "a", n: 2 }, { id: "c" }], key, able);
  assert.deepEqual(ticks(kept), ["a"]);
  assert.equal(kept.get("a").n, 2);
});

test("a row that cannot be ticked is never ticked, by the header's box or kept", () => {
  const rows = [{ id: "a" }, { id: "b", locked: true }];
  const ticked = tickShown(new Map(), rows, key, able);
  assert.deepEqual(ticks(ticked), ["a"]);
  assert.equal(tickState(ticked, rows, key, able), "all");
  assert.deepEqual(ticks(keepTicked(new Map([["b", rows[1]]]), rows, key, able)), []);
  assert.equal(tickState(new Map(), [rows[1]], key, able), "none");
});

test("ticked rows copy as lines of tab-separated columns", () => {
  const columns = [{ label: "Name", value: (row) => row.name }, { label: "Groups", value: (row) => row.groups }];
  assert.equal(rowsAsText([{ name: "web\t1", groups: ["a", "b"] }], columns), "Name\tGroups\nweb 1\ta, b");
});
