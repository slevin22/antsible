// Starting files from Antsible's examples: which example fits a file, and filling in what a form
// knows.

import assert from "node:assert/strict";
import test   from "node:test";
import { readFileSync, readdirSync } from "node:fs";

import { exampleKindOf, fillExample, nameIn, slugOf } from "../../antsible/web/examples.js";

const web = new URL("../../antsible/web/", import.meta.url);
// The kinds the server has an example of (antsible/config/examples.py KINDS).
const served = new Set([...readFileSync(new URL("../../antsible/config/examples.py", import.meta.url), "utf-8")
  .matchAll(/^ {4}"([a-z-]+)"\s*:/gm)].map((found) => found[1]));

test("each config file finds the example of its kind", () => {
  const kinds = {
    "instance.yml": "instance",
    "orgs/web/org.yml": "organization",
    "orgs/web/credentials.yml": "credentials",
    "orgs/web/credentials.d/deploy.yml": "credential",
    "orgs/web/credential-types/cloud.yml": "credential-type",
    "orgs/web/library.yml": "library",
    "orgs/web/environments/tools.yml": "environment",
    "orgs/web/schedules/read-dc.yml": "inventory-read",
    "orgs/web/inventories/dc/inventory.yml": "inventory",
    "orgs/web/inventories/dc/hosts/hosts.yml": "hosts",
    "orgs/web/inventories/dc/hosts/group_vars/web.yml": "group-vars",
    "orgs/web/inventories/dc/hosts/aws_ec2.yml": "inventory-plugin",
    "orgs/web/projects/site/project.yml": "project",
    "orgs/web/projects/site/templates/Deploys/Web/deploy.yml": "template",
    "orgs/web/projects/site/templates/deploy.d/template.yml": "template",
    "orgs/web/projects/site/workflows/release.yml": "workflow",
    "orgs/web/projects/site/workflows/release.d/workflow.yml": "workflow",
    "orgs/web/projects/site/schedules/nightly.yml": "schedule",
    "preferences/local/pat.yml": "preferences",
  };
  for (const [path, kind] of Object.entries(kinds)) {
    assert.equal(exampleKindOf(path), kind, path);
    assert.ok(served.has(kind), `no example of ${kind}`);
  }
  assert.equal(exampleKindOf("orgs/web/inventories/dc/inventory.yml", "name: X\nfrom: dc\nlimit: web\n"), "inventory-filtered");
  assert.equal(exampleKindOf("orgs/web/inventories/dc/inventory.yml", "name: X\nsource:\n  project: site\n"), "inventory-source");
  assert.equal(exampleKindOf("orgs/web/inventories/dc/inventory.yml", "name: X\ncombine:\n  - a\n"), "inventory-combined");
  assert.equal(exampleKindOf("orgs/web/inventories/dc/inventory.yml", "name: X\nsources:\n  - name: A\n    files: hosts\n"), "inventory-sources");
  // Pieces of a .d folder and shared pieces have no example of their own.
  assert.equal(exampleKindOf("orgs/web/projects/site/templates/deploy.d/survey.d/ticket.yml"), "");
  assert.equal(exampleKindOf("orgs/web/shared/ticket.yml"), "");
});

test("every example a page asks for is one the server has", () => {
  for (const name of readdirSync(web).filter((file) => file.endsWith(".js"))) {
    const text = readFileSync(new URL(name, web), "utf-8");
    // readExample("x"), the kind: given to openExample, and an EXAMPLE_OF table's values.
    const places = [...text.matchAll(/readExample\("[a-z-]+"\)/g), ...text.matchAll(/openExample\([^{]*\{\s*kind: [^,\n]*/g),
                    ...text.matchAll(/EXAMPLE_OF = \{[^}]*\}/g)].map((found) => found[0]);
    for (const place of places) {
      for (const [, kind] of place.matchAll(/"([a-z-]+)"(?!:)/g)) assert.ok(served.has(kind), `${name}: no example of ${kind}`);
    }
  }
});

test("a form's values go into the example's top-level settings, never its comments", () => {
  const text = "# name: commented\nname: Deploy web\nplaybook: site.yml\nsteps:\n  one:\n    run: deploy-web\n    # run: other\n";
  const filled = fillExample(text, { name: "Patch: all", playbook: "", missing: "x" }, { run: "patch" });
  assert.equal(filled, "# name: commented\nname: \"Patch: all\"\nplaybook: site.yml\nsteps:\n  one:\n    run: patch\n    # run: other\n");
});

test("names read from a file and made into file names", () => {
  assert.equal(nameIn("# x\nname: \"Deploy: web\"\n"), "Deploy: web");
  assert.equal(nameIn("name: 'It''s'\n"), "It's");
  assert.equal(nameIn("name: Release the website   # shown\n"), "Release the website");
  assert.equal(nameIn("description: none\n"), "");
  assert.equal(slugOf("Release the Website!"), "release-the-website");
  assert.equal(slugOf("  --Café 2--"), "cafe-2");
  assert.equal(slugOf(""), "");
});
