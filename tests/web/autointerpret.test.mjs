// Auto interpret's pure parts: which playbooks and inventory files are offered ticked, the names
// proposed and the clashes refused, the variables a survey asks for, the inventory each template
// runs on, and the files written.

import assert from "node:assert/strict";
import test   from "node:test";

import { clashes, definedVariables, filesToWrite, inventoryNames, inventoryRows, labelFor, nearestInventory,
         playbookRows, takenNames, templateDraft, undefinedVariables } from "../../antsible/web/autointerpret.js";

const PROJECT = {
  slug: "site", name: "Site", repositories: [{ name: "main" }],
  playbooks: [{ repository: "main", path: "site.yml", plays: ["Configure the site"] },
              { repository: "main", path: "playbooks/patch-servers.yml", plays: [""] },
              { repository: "main", path: "playbooks/backup.yml", plays: ["Backup"] }],
  inventory_files: [{ repository: "main", path: "inventory/production.ini" }, { repository: "main", path: "inventory/staging.ini" },
                    { repository: "main", path: "hosts" }],
};
const TEMPLATES = [{ project: "site", slug: "backup", name: "Backup", playbook: "playbooks/backup.yml", repository: "main" },
                   { project: "other", slug: "patch", name: "Patch", playbook: "playbooks/patch-servers.yml", repository: "main" }];
const INVENTORIES = [{ slug: "staging", name: "Staging", sources: [{ kind: "project", project: "site", repository: "", path: "inventory/staging.ini" }] }];

// ---------------------------------------------------------------------------- step 1

test("playbooks a template of this project runs are offered unticked; the rest ticked", () => {
  const rows = playbookRows(PROJECT, TEMPLATES);
  assert.deepEqual(rows.map((row) => [row.path, row.chosen]),
                   [["site.yml", true], ["playbooks/patch-servers.yml", true], ["playbooks/backup.yml", false]]);
  assert.deepEqual(rows[2].runBy.map((item) => item.name), ["Backup"]);
  assert.deepEqual(rows[1].runBy, [], "a template of another project does not count");
});

test("names come from the first play, or the file, and never clash with what is there", () => {
  const rows = playbookRows(PROJECT, TEMPLATES, ["configure_the_site"]);
  assert.equal(rows[0].name, "Configure the site");
  assert.equal(rows[0].slug, "configure_the_site_2", "a file already in the folder is not reused");
  assert.equal(rows[1].name, "Patch servers");
  assert.equal(rows[1].slug, "patch-servers");
  assert.equal(rows[2].name, "Backup 2", "the existing template's name is taken");
  assert.equal(rows[2].slug, "backup_2");
});

test("two playbooks proposing the same name get one each", () => {
  const project = { ...PROJECT, playbooks: [{ repository: "main", path: "a.yml", plays: ["Deploy"] },
                                            { repository: "main", path: "b.yml", plays: ["Deploy"] }] };
  const rows = playbookRows(project, []);
  assert.deepEqual(rows.map((row) => [row.name, row.slug]), [["Deploy", "deploy"], ["Deploy 2", "deploy_2"]]);
});

// ---------------------------------------------------------------------------- step 2

test("inventory files an inventory reads are offered unticked; the first repository stands for none named", () => {
  const rows = inventoryRows(PROJECT, INVENTORIES);
  assert.deepEqual(rows.map((row) => [row.path, row.chosen]),
                   [["inventory/production.ini", true], ["inventory/staging.ini", false], ["hosts", true]]);
  assert.deepEqual(rows[1].readBy.map((item) => item.slug), ["staging"]);
});

test("inventory names say which file, without the words that say nothing", () => {
  assert.deepEqual(inventoryNames("inventory/production.ini", "Site"), { name: "Site production", slug: "site_production" });
  assert.deepEqual(inventoryNames("hosts", "Site"), { name: "Site", slug: "site" });
  assert.deepEqual(inventoryNames("envs/eu-west/hosts.yml", "Web"), { name: "Web envs eu west", slug: "web_envs_eu_west" });
  const rows = inventoryRows(PROJECT, [{ slug: "site", name: "Site", sources: [] }]);
  assert.deepEqual(rows.at(-1), { ...rows.at(-1), name: "Site 2", slug: "site_2" });
});

// ---------------------------------------------------------------------------- clashes

test("clashes are found among ticked rows only, each said at its row", () => {
  const rows = [{ key: "a", path: "a.yml", chosen: true, name: "Deploy", slug: "deploy" },
                { key: "b", path: "b.yml", chosen: true, name: "Deploy", slug: "deploy" },
                { key: "c", path: "c.yml", chosen: false, name: "Deploy", slug: "deploy" },
                { key: "d", path: "d.yml", chosen: true, name: "Old", slug: "fresh" },
                { key: "e", path: "e.yml", chosen: true, name: "New", slug: "old" },
                { key: "f", path: "f.yml", chosen: true, name: " ", slug: "Bad name" }];
  const found = clashes(rows, { names: ["Old"], files: ["old"] });
  assert.match(found.get("a"), /b\.yml would get the same name/);
  assert.match(found.get("b"), /a\.yml would get the same name/);
  assert.equal(found.has("c"), false);
  assert.match(found.get("d"), /already a template called Old/);
  assert.match(found.get("e"), /file name old is already used/);
  assert.match(found.get("f"), /Give the template a name/);
  assert.equal(clashes(rows.slice(3, 5), { kind: "inventory" }).size, 0);
  assert.match(clashes([{ ...rows[4], slug: "x y" }], { kind: "inventory" }).get("e"), /folder name/);
});

test("names already in the config are taken even when they did not load", () => {
  const paths = ["orgs/o/projects/site/templates/deploy.yml", "orgs/o/projects/site/templates/web/patch.yaml",
                 "orgs/o/projects/site/templates/big.d/template.yml", "orgs/o/projects/site/templates/big.d/survey.d/x.yml",
                 "orgs/o/projects/other/templates/elsewhere.yml", "orgs/o/inventories/dc/inventory.yml", "orgs/o/inventories/dc/hosts/hosts.yml"];
  assert.deepEqual(takenNames(paths, "o", "site"), { files: ["deploy", "patch", "big"], folders: ["dc"] });
});

// ---------------------------------------------------------------------------- variables

const PLAYBOOK = `
- name: Deploy
  hosts: "{{ target_hosts }}"
  vars:
    app_port: 8080
    app_user: web
  vars_prompt:
  - name: release
    prompt: Which release?
  tasks:
    # {{ commented_out }}
    - name: Put the release in place
      ansible.builtin.unarchive:
        src: "{{ download_url }}/{{ release }}.tar.gz"
        dest: "/srv/{{ app_user }}"
        owner: "{{ app_user | default('www') }}"
      when: inventory_hostname in groups['web']
    - ansible.builtin.set_fact:
        computed: "{{ app_port + 1 }}"
    - name: Check
      ansible.builtin.command: "curl {{ ansible_host }}:{{ computed }} {{ hostvars[inventory_hostname].x }}"
      register: checked
    - debug: msg="{{ checked.stdout }} {{ item.name | upper }} {{ optional_note | d('') }} {{ lookup('env', 'HOME') }}"
      loop: "{{ users }}"
      loop_control:
        loop_var: person
    - debug: msg="{{ person }} {{ extra if extra is defined else 'none' }} {{ api_token }} {{ api_token }}"
    - template: src=x dest=y
      vars: { inline_one: 1, inline_two: 2 }
    - debug: msg="{{ inline_one }}{% for name, value in pairs %}{{ name }}{{ value }}{% endfor %}{% set local = 1 %}{{ local }}"
`;

test("a playbook's own definitions are found", () => {
  const defined = definedVariables(PLAYBOOK);
  for (const name of ["app_port", "app_user", "release", "computed", "checked", "person", "inline_one", "inline_two", "name", "value", "local"]) {
    assert.ok(defined.has(name), name);
  }
  assert.equal(defined.has("download_url"), false);
});

test("the variables to ask for are those used but not defined, defaulted, tested or Ansible's own", () => {
  assert.deepEqual(undefinedVariables(PLAYBOOK), ["target_hosts", "download_url", "users", "api_token", "pairs"]);
});

test("set_fact in key=value form and vars on a dash's line are definitions too", () => {
  const text = "- hosts: all\n  tasks:\n    - set_fact: one=1 two={{ three }}\n    - debug: msg={{ one }}{{ two }}\n- vars:\n    four: 4\n  hosts: x\n  tasks:\n    - debug: msg={{ four }}\n";
  assert.deepEqual(undefinedVariables(text), ["three"]);
});

test("question labels read as words", () => {
  assert.equal(labelFor("app_version"), "App version");
  assert.equal(labelFor("x"), "X");
});

// ---------------------------------------------------------------------------- hosts

test("a template runs on the only inventory, or the nearest to its playbook in its repository", () => {
  const book = { repository: "main", path: "playbooks/web/site.yml" };
  assert.equal(nearestInventory(book, []), "");
  assert.equal(nearestInventory(book, [{ value: "a", repository: "main", path: "inventory/hosts" }]), "a");
  assert.equal(nearestInventory(book, [{ value: "far", repository: "main", path: "inventory/hosts" },
                                       { value: "near", repository: "main", path: "playbooks/web/hosts.ini" },
                                       { value: "mid", repository: "main", path: "playbooks/hosts.ini" }]), "near");
  assert.equal(nearestInventory(book, [{ value: "other", repository: "ops", path: "playbooks/web/hosts" },
                                       { value: "own", repository: "main", path: "x/y/z/hosts" }]), "own");
  // Equally near: the first offered.
  assert.equal(nearestInventory({ repository: "main", path: "site.yml" }, [{ value: "p", repository: "main", path: "inventory/production.ini" },
                                                                           { value: "s", repository: "main", path: "inventory/staging.ini" }]), "p");
});

// ---------------------------------------------------------------------------- files

test("the files written: each ticked inventory in the short source form, each ticked template with its survey", () => {
  const playbooks = playbookRows(PROJECT, TEMPLATES);
  playbooks[0].variables = ["release", "app_port"];
  playbooks[0].asked = new Set(["release"]);
  playbooks[1].chosen = false;
  const inventories = inventoryRows(PROJECT, INVENTORIES);
  inventories[2].chosen = false;
  const wanted = filesToWrite({ organization: "o", project: PROJECT, playbooks, inventories, hostsOf: () => "site_production" });
  assert.deepEqual([...wanted.keys()], ["orgs/o/inventories/site_production/inventory.yml",
                                        "orgs/o/projects/site/templates/configure_the_site.yml"]);
  assert.equal(wanted.get("orgs/o/inventories/site_production/inventory.yml"),
               "name: Site production\nsource: { project: site, path: inventory/production.ini }\n");
  assert.equal(wanted.get("orgs/o/projects/site/templates/configure_the_site.yml"), [
    "name: Configure the site", "playbook: site.yml", "inventories:", "  - site_production", "survey:",
    "  release: { label: Release, type: text, required: true }", ""].join("\n"));
});

test("a template with no inventory says none, and one of several repositories says which", () => {
  const [row] = playbookRows({ ...PROJECT, repositories: [{ name: "main" }, { name: "ops" }],
                               playbooks: [{ repository: "ops", path: "site.yml", plays: ["Site"] }] }, []);
  const draft = templateDraft(row, { named: true });
  assert.equal(draft.repository, "ops");
  assert.deepEqual(draft.inventories, []);
  const wanted = filesToWrite({ organization: "o", project: { ...PROJECT, repositories: [{ name: "main" }, { name: "ops" }] },
                                playbooks: [row], inventories: [{ chosen: true, slug: "ops", name: "Ops", repository: "ops", path: "hosts" }],
                                hostsOf: () => "" });
  assert.equal(wanted.get("orgs/o/projects/site/templates/site.yml"), "name: Site\nplaybook: site.yml\nrepository: ops\n");
  assert.equal(wanted.get("orgs/o/inventories/ops/inventory.yml"), "name: Ops\nsource: { project: site, repository: ops, path: hosts }\n");
});
