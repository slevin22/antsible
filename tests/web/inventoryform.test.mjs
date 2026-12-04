// Writing an inventory's file from the form: its sources, or the short form one source allows.

import assert from "node:assert/strict";
import test   from "node:test";

import { inventoryYaml, kindOf, newSource, sourcesProblem, sourcesYaml, startingFiles } from "../../antsible/web/inventoryform.js";

const files     = (name, path) => ({ ...newSource("files"), name, files: path });
const project   = (name, path) => ({ ...newSource("project"), name, project: "site", path });
const inventory = (name, slug, limit = "") => ({ ...newSource("inventory"), name, inventory: slug, limit });

test("one source of a short form is written in that form", () => {
  assert.deepEqual(sourcesYaml([files("Hosts", "hosts")]), {});
  assert.deepEqual(sourcesYaml([project("Project file", "inv.yml")]),
                   { source: { project: "site", repository: undefined, path: "inv.yml" } });
  assert.deepEqual(sourcesYaml([inventory("dc", "dc", "web")]), { from: "dc", limit: "web" });
  assert.deepEqual(sourcesYaml([inventory("dc", "dc"), inventory("cloud", "cloud")]), { combine: ["dc", "cloud"] });
});

test("anything else is a sources list, in order", () => {
  const text = inventoryYaml({ name: "DC", description: "", credentials: [],
                               sources: [files("Racks", "racks"), project("CMDB", "inv.yml"), inventory("Web", "dc", "web:&prod")] });
  assert.equal(text, [
    "name: DC", "sources:", "  - { name: Racks, files: racks }", "  - { name: CMDB, project: site, path: inv.yml }",
    "  - { name: Web, inventory: dc, limit: \"web:&prod\" }", ""].join("\n"));
  assert.ok(sourcesYaml([files("Hosts", "hosts"), files("Cloud", "cloud/aws_ec2.yml")]).sources);
  assert.ok(sourcesYaml([inventory("Other", "dc")]).sources);
});

test("kinds follow the server's", () => {
  assert.equal(kindOf([files("Hosts", "hosts")]), "files");
  assert.equal(kindOf([project("P", "x")]), "source");
  assert.equal(kindOf([inventory("dc", "dc", "web")]), "filtered");
  assert.equal(kindOf([inventory("dc", "dc"), inventory("c", "c", "x")]), "combined");
  assert.equal(kindOf([files("Hosts", "hosts"), project("P", "x")]), "several");
});

test("new sources get names of their own", () => {
  assert.equal(newSource("files", ["Hosts"]).name, "Hosts 2");
  assert.equal(newSource("files", ["Hosts"]).files, "");
  assert.equal(newSource("inventory", ["Inventory", "Inventory 2"]).name, "Inventory 3");
});

test("sources that cannot be saved say why", () => {
  assert.equal(sourcesProblem([]), "Give the inventory a source.");
  assert.match(sourcesProblem([files("A", "hosts"), files("A", "more")]), /Two sources are called A/);
  assert.match(sourcesProblem([files("A", "inventory.yml")]), /folder or file/);
  assert.match(sourcesProblem([files("A", "../other/hosts")]), /folder or file/);
  assert.match(sourcesProblem([project("A", "")]), /project and the file/);
  assert.match(sourcesProblem([inventory("A", "")]), /choose the inventory/);
  assert.equal(sourcesProblem([files("A", "cloud/aws_ec2.yml"), inventory("B", "dc")]), "");
});

test("a new inventory starts a file for each source of its own", () => {
  assert.deepEqual(startingFiles([files("Hosts", "hosts"), files("Racks", "racks/"), files("Cloud", "cloud/aws_ec2.yml"),
                                  files("Script", "cloud/list.py"), project("P", "x"), files("Bad", "../x")]),
                   [["hosts/hosts.yml", "hosts"], ["racks/hosts.yml", "hosts"], ["cloud/aws_ec2.yml", "inventory-plugin"]]);
});

test("an inventory lists the collections its sources need, and none when it needs none", () => {
  const sources = [files("Proxmox", "proxmox.yml")];
  assert.match(inventoryYaml({ name: "Lab", description: "", credentials: [], collections: ["community.proxmox"], sources }),
               /^collections:\n {2}- community\.proxmox$/m);
  assert.doesNotMatch(inventoryYaml({ name: "Lab", description: "", credentials: [], collections: [], sources }), /collections/);
});

test("a cache timeout is written when given, 0 included, and left out when empty", () => {
  const sources = [files("Proxmox", "proxmox.yml")];
  const yaml = (cache_minutes) => inventoryYaml({ name: "Lab", description: "", credentials: [], sources, cache_minutes });
  assert.match(yaml(30), /^cache_minutes: 30$/m);
  assert.match(yaml(0), /^cache_minutes: 0$/m);
  assert.doesNotMatch(yaml(null), /cache_minutes/);
});
