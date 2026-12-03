// Reading and writing an inventory's hosts.yml.

import assert from "node:assert/strict";
import test   from "node:test";

import { hostsYaml, readHosts } from "../../src/ansible_log_viewer/web/hostseditor.js";

test("nested groups are read flat, with inline variables", () => {
  const { groups, hosts } = readHosts({ all: { children: {
    web: { hosts: { web1: { ansible_host: "10.0.0.1" }, web2: null } },
    prod: { children: { web: {} }, vars: { tier: "prod" } } } } });
  assert.deepEqual(groups.get("prod"), { hosts: [], children: ["web"], vars: { tier: "prod" } });
  assert.deepEqual(groups.get("web").hosts, ["web1", "web2"]);
  assert.deepEqual(hosts.get("web1"), { ansible_host: "10.0.0.1" });
});

test("hosts and groups are written flat under all", () => {
  const text = hostsYaml(
    [{ name: "web1", groups: ["web"] }, { name: "lone", groups: [] }],
    [{ name: "web", children: [] }, { name: "prod", children: ["web"] }, { name: "empty", children: [] }]);
  assert.equal(text, ["all:", "  hosts:", "    lone: {}", "  children:", "    web:", "      hosts:",
                      "        web1: {}", "    prod:", "      children:", "        web: {}", "    empty: {}", ""].join("\n"));
});
