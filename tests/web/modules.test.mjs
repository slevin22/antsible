// Every page script parses and links: a name declared twice, or an import that does not exist,
// stops a whole page. Scripts that need a browser may fail later; only load errors count here.

import assert from "node:assert/strict";
import test   from "node:test";
import { readdirSync } from "node:fs";

const folder = new URL("../../src/ansible_log_viewer/web/", import.meta.url);

for (const name of readdirSync(folder).filter((file) => file.endsWith(".js"))) {
  test(`${name} loads`, async () => {
    try {
      await import(new URL(name, folder));
    } catch (error) {
      assert.ok(!(error instanceof SyntaxError), `${name}: ${error.message}`);
    }
  });
}
