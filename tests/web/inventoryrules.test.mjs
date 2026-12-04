// The Groups editor's files: glob patterns as regexes, if/then rules as Jinja expressions, and
// rules.yml read back into the builder only when it is still in the builder's shapes.

import assert from "node:assert/strict";
import test   from "node:test";

import { composeExpressions, condition, globToRegex, groupConditions, patternTester, readHostLines,
         readRules, readStatic, ruleApplies, ruleProblem, rulesYaml, staticYaml } from "../../antsible/web/inventoryrules.js";

const rule = (subject, op, value, action, target, to = "") => ({ subject, op, value, action, target, to });

test("globs become anchored regexes the way the server's file says", () => {
  assert.equal(globToRegex("web*"), "^web.*$");
  assert.equal(globToRegex("db-?.example.com"), "^db-.\\.example\\.com$");
  assert.equal(globToRegex("rack[0-9][!a]"), "^rack[0-9][^a]$");
  assert.equal(globToRegex("a+b(c)|d$^{1}"), "^a\\+b\\(c\\)\\|d\\$\\^\\{1\\}$");
  assert.equal(globToRegex("odd["), "^odd\\[$");
  const glob = patternTester({ kind: "glob", pattern: "web*" });
  assert.deepEqual(["web1", "myweb", "web"].filter(glob), ["web1", "web"]);
  // A regex matches from the start of the name, as Ansible's match test does.
  const regex = patternTester({ kind: "regex", pattern: "db\\d" });
  assert.deepEqual(["db1", "db10", "xdb1"].filter(regex), ["db1", "db10"]);
  assert.equal(patternTester({ kind: "regex", pattern: "(" }), null);
});

test("each kind of condition is one Jinja expression", () => {
  assert.equal(condition(rule("env", "equals", "prod")), "env == 'prod'");
  assert.equal(condition(rule("port", "equals", "22")), "port == 22");
  assert.equal(condition(rule("inventory_hostname", "matches", "^web")), "inventory_hostname is match('^web')");
  assert.equal(condition(rule("tags", "contains", "it's")), "'it\\'s' in tags");
  assert.equal(condition(rule("x", "defined", "")), "x is defined");
  assert.equal(condition(rule("x", "undefined", "")), "x is not defined");
  assert.equal(condition(rule("memory", "more", "4096")), "memory | float > 4096");
  assert.equal(condition(rule("name", "less", "m")), "name < 'm'");
  assert.equal(condition(rule("path", "equals", "C:\\x")), "path == 'C:\\\\x'");
});

test("rules for one variable nest, the lowest winning; group rules join with or", () => {
  const rules = [rule("env", "equals", "prod", "set", "tier", "gold"), rule("x", "defined", "", "group", "has_x"),
                 rule("inventory_hostname", "matches", "^db", "set", "tier", "data"),
                 rule("env", "equals", "test", "group", "has_x")];
  assert.deepEqual([...composeExpressions(rules)], [["tier",
    "('data' if (inventory_hostname is match('^db')) else ('gold' if (env == 'prod') else tier))"]]);
  const groups = groupConditions({ patterns: [{ group: "has_x", kind: "glob", pattern: "x*" }], rules });
  assert.deepEqual(groups.get("has_x"), { parts: ["inventory_hostname is match('^x.*$')", "(x is defined)", "(env == 'test')"],
                                          globs: ["x*"] });
});

test("the builder's rules.yml reads back into the builder, and other text stays text", () => {
  const model = {
    patterns: [{ group: "webs", kind: "glob", pattern: "web*" }, { group: "dbs", kind: "regex", pattern: "db\\d+" },
               { group: "webs", kind: "regex", pattern: "www" }],
    rules: [rule("env", "equals", "prod", "group", "production"), rule("x", "undefined", "", "group", "webs"),
            rule("inventory_hostname", "matches", "^web", "set", "role", "front"),
            rule("memory", "more", "4096", "set", "role", "big"), rule("tags", "contains", "a (b) or 'c'", "set", "size", "3")],
  };
  const text = rulesYaml(model);
  assert.match(text, /^plugin: ansible\.builtin\.constructed$/m);
  assert.match(text, / {2}# glob: web\*\n {2}webs: "inventory_hostname is match\('\^web\.\*\$'\) or inventory_hostname is match\('www'\) or \(x is not defined\)"/);
  const read = readRules(text);
  assert.ok(read);
  assert.equal(rulesYaml(read), text);
  // Read back group by group: a group's pattern rows together.
  assert.deepEqual(read.patterns, [model.patterns[0], model.patterns[2], model.patterns[1]]);
  assert.deepEqual(read.rules.filter((item) => item.action === "set"), model.rules.filter((item) => item.action === "set"));
  // Changed by hand: back to the builder only while it is still in the builder's shapes.
  assert.equal(readRules(text.replace("env == 'prod'", "env == 'prod' and x")), null);
  assert.equal(readRules(`${text}keyed_groups:\n  - key: tier\n`), null);
  assert.equal(readRules(text.replace("# glob: web*", "# glob: www*")), null);
  assert.ok(readRules(text.replace(/^#.*\n/gm, "# My own heading\n")));
  assert.deepEqual(readRules(""), { patterns: [], rules: [] });
  assert.deepEqual(readRules("plugin: ansible.builtin.constructed\nstrict: false\ngroups:\n  a: 'x is defined'\n"), null);
  assert.deepEqual(readRules("plugin: ansible.builtin.constructed\nstrict: false\ngroups:\n  a: \"(x is defined)\"\n"),
                   { patterns: [], rules: [rule("x", "defined", "", "group", "a")] });
});

test("rules are checked before they are written, and previewed against hosts", () => {
  assert.equal(ruleProblem(rule("env", "equals", "prod", "set", "tier", "gold"), 0), "");
  assert.match(ruleProblem(rule("", "equals", "prod", "set", "tier", "gold"), 0), /name the variable/);
  assert.match(ruleProblem(rule("env", "more", "", "set", "tier", "gold"), 1), /^Rule 2: give the value/);
  assert.match(ruleProblem(rule("env", "equals", "prod", "group", "yes"), 0), /name the group/);
  const host = { name: "web1", vars: { env: "prod", memory: 8192, tags: ["a", "b"] } };
  assert.ok(ruleApplies(rule("env", "equals", "prod"), host));
  assert.ok(ruleApplies(rule("memory", "more", "4096"), host));
  assert.ok(ruleApplies(rule("tags", "contains", "b"), host));
  assert.ok(ruleApplies(rule("inventory_hostname", "matches", "web"), host));
  assert.ok(!ruleApplies(rule("missing", "equals", ""), host));
  assert.ok(ruleApplies(rule("missing", "undefined", ""), host));
});

test("hosts are added one a line with their variables, and groups.yml round-trips", () => {
  assert.deepEqual(readHostLines("web9 ansible_host=10.0.0.9 port=22 enabled=true\n\n  db9  \n"), { problem: "", hosts: [
    { name: "web9", vars: { ansible_host: "10.0.0.9", port: 22, enabled: true } }, { name: "db9", vars: {} }] });
  assert.match(readHostLines("ok\nbad name=x y\n").problem, /^Line 2: “y” is not name=value/);
  assert.match(readHostLines("b@d\n").problem, /not a host name/);
  const data = { all: { hosts: { extra: { ansible_host: "10.0.0.9" } }, vars: { zone: "a" },
                        children: { picked: { hosts: { web1: {}, db1: null } } } } };
  const model = readStatic(data);
  assert.deepEqual(model.groups, [{ name: "picked", hosts: ["web1", "db1"], children: [], vars: {} }]);
  assert.equal(staticYaml(model), ["all:", "  hosts:", "    extra: { ansible_host: 10.0.0.9 }", "  vars: { zone: a }",
                                   "  children:", "    picked:", "      hosts:", "        web1: {}", "        db1: {}", ""].join("\n"));
  assert.equal(staticYaml({ hosts: [], groups: [] }), "all: {}\n");
});
