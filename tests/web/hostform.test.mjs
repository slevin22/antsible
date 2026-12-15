// The host panel's form: which hosts it may change, and the files a change writes.

import assert from "node:assert/strict";
import test   from "node:test";

import { applyHostChange, editableSource, hostVarsFiles } from "../../antsible/web/hostform.js";
import { changedFiles, hostsModel }                       from "../../antsible/web/hostseditor.js";

const FOLDER = "orgs/default/inventories/fleet/hosts";

// A folder as the files API answers: web1 in web with an inline variable and one in host_vars/,
// db1 in db, and dyn1 known only from host_vars/ (a dynamic source's host).
function fleet() {
  return hostsModel({
    folder: FOLDER, hosts_file: `${FOLDER}/hosts.yml`, header: [], readable: true, sources: [],
    hosts: { all: { children: { web: { hosts: { web1: { ansible_host: "10.0.0.1" } } }, db: { hosts: { db1: null } } } } },
    group_vars: {}, host_vars: { web1: { port: 8080 }, dyn1: { zone: "a" } },
  });
}

const INVENTORIES = [
  { slug: "fleet", can_edit: true, sources: [{ name: "Fleet", kind: "files", files: "hosts" },
                                             { name: "Groups", kind: "files", files: "groups.yml" }] },
  { slug: "locked", can_edit: false, sources: [{ name: "Fleet", kind: "files", files: "hosts" }] },
  { slug: "elsewhere", can_edit: true, sources: [{ name: "Site", kind: "project", files: "" }] },
];

test("a host from an inventory's own folder may be edited, by those who may edit it", () => {
  assert.equal(editableSource({ slug: "fleet", sources: ["Fleet"] }, INVENTORIES)?.name, "Fleet");
  assert.equal(editableSource({ slug: "fleet", sources: [] }, INVENTORIES)?.name, "Fleet");
  assert.equal(editableSource({ slug: "locked", sources: ["Fleet"] }, INVENTORIES), null);
  assert.equal(editableSource({ slug: "elsewhere", sources: ["Site"] }, INVENTORIES), null);
});

test("a host added by the Groups editor's one file is not edited here", () => {
  assert.equal(editableSource({ slug: "fleet", sources: ["Groups"] }, INVENTORIES), null);
});

test("renaming a host moves its variables file and keeps inline variables inline", () => {
  const model = fleet();
  assert.equal(applyHostChange(model, "web1", { name: "web01", groups: ["web"], vars: { ansible_host: "10.0.0.1", port: 8080 } }), "");
  const { wanted, removed } = changedFiles(model);
  assert.match(wanted.get(`${FOLDER}/hosts.yml`), /web01: \{ ansible_host: 10\.0\.0\.1 \}/);
  assert.equal(wanted.get(`${FOLDER}/host_vars/web01.yml`), "port: 8080\n");
  assert.ok(removed.includes(`${FOLDER}/host_vars/web1.yml`));
});

test("a group typed for a host is made, so hosts.yml lists it", () => {
  const model = fleet();
  assert.equal(applyHostChange(model, "db1", { name: "db1", groups: ["db", "backup"], vars: {} }), "");
  assert.ok(model.groups.some((group) => group.name === "backup"));
  assert.match(changedFiles(model).wanted.get(`${FOLDER}/hosts.yml`), /backup:\n\s+hosts:\n\s+db1:/);
});

test("a bad name, a taken name or a bad group is refused, and nothing changes", () => {
  const model = fleet();
  assert.match(applyHostChange(model, "web1", { name: "web 1", groups: [], vars: {} }), /not a host name/);
  assert.match(applyHostChange(model, "web1", { name: "db1", groups: [], vars: {} }), /already a host called db1/);
  assert.match(applyHostChange(model, "web1", { name: "web1", groups: ["2fast"], vars: {} }), /not a group name/);
  assert.deepEqual(model.hosts.find((host) => host.name === "web1").groups, ["web"]);
});

test("saving leaves a host known only from host_vars out of hosts.yml", () => {
  const model = fleet();
  assert.equal(applyHostChange(model, "db1", { name: "db1", groups: ["db"], vars: {} }), "");
  const { wanted } = changedFiles(model);
  assert.doesNotMatch(wanted.get(`${FOLDER}/hosts.yml`), /dyn1/);
  assert.equal(wanted.get(`${FOLDER}/host_vars/dyn1.yml`), "zone: a\n");
});

test("a host known only from host_vars and given groups is listed under them", () => {
  const model = fleet();
  model.hosts.find((host) => host.name === "dyn1").groups = ["web"];
  assert.match(changedFiles(model).wanted.get(`${FOLDER}/hosts.yml`), /dyn1: \{\}/);
});

test("a dynamic source's host changes only its host_vars file", () => {
  const model = fleet();
  assert.match(applyHostChange(model, "dyn1", { name: "dyn1", groups: [], vars: {} }), /not in hosts\.yml/);
  const kept = hostVarsFiles(model, "dyn1", { zone: "b" });
  assert.deepEqual([...kept.wanted], [[`${FOLDER}/host_vars/dyn1.yml`, "zone: b\n"]]);
  assert.deepEqual(hostVarsFiles(model, "dyn1", {}).removed, [`${FOLDER}/host_vars/dyn1.yml`]);
  assert.deepEqual(hostVarsFiles(model, "new1", {}), { wanted: new Map(), removed: [] });
});
