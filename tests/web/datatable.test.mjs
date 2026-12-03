// The table engine's ordering and search.

import assert from "node:assert/strict";
import test   from "node:test";

import { compare, plainText, searched } from "../../src/ansible_log_viewer/web/datatable.js";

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
