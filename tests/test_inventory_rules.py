"""An inventory's rules source: the allowlist its expressions are held to, the config's problems
when they fail, the paths runs get (always the checked file, after the sources it works on), and
its listing for the page (what the rules add, read with Ansible itself)."""

# =============================================================================
# Imports
# =============================================================================

import json
import os
import shutil
import subprocess
import threading

from pathlib import Path
from typing  import Any

import pytest

from antsible.config.loader   import load_config
from antsible.config.model    import Organization
from antsible.inventories     import InventoryFailed, InventoryPaths
from antsible.inventory_rules import expression_problem, rules_problems
from antsible.inventory_store import InventoryStore, rules_added
from antsible.projects        import ProjectFiles

from test_config import write


# =============================================================================
# Constants
# =============================================================================

INVENTORY = """\
name: Ruled
sources:
  - name: Hosts
    files: hosts
  - name: Groups
    files: groups.yml
  - name: Rules
    rules: rules.yml
"""
HOSTS  = ("all:\n  children:\n    web:\n      hosts:\n        web1: { env: prod }\n"
          "        web2: { env: test, role: old }\n    db:\n      hosts:\n        db1: {}\n")
# Made by hand and by ticking rows: a host of its own, and a group of hosts from elsewhere.
GROUPS = ("all:\n  hosts:\n    extra1: { ansible_host: 10.0.0.9 }\n  children:\n"
          "    picked:\n      hosts:\n        web2: {}\n        db1: {}\n")
RULES  = """\
plugin: ansible.builtin.constructed
strict: false
use_vars_plugins: true
groups:
  # glob: web*
  webs: inventory_hostname is match('^web.*$')
  production: (env == 'prod')
compose:
  role: ('front' if (inventory_hostname is match('^web')) else role)
  site: ('east' if ('extra' in inventory_hostname) else site)
  zone: rack | upper
"""

ACCEPTED = [
    "inventory_hostname is match('^web.*$')",
    "('a' if (env == 'prod') else role)",
    "x | float > 5",
    "'web' in inventory_hostname",
    "hostvars['web1']['env'] == 'prod'",
    "x is not defined",
    "x in ['a', 'b'] and not (y is none)",
    "x | default('y') | lower",
    "-1 < x",
    "tier | regex_replace('-.*', '') | upper",
    "ansible_distribution_version is version('9', '>=')",
]
REFUSED = [
    ("''.__class__", "__"),
    ("lookup('pipe','id')", "Calling"),
    ("x.foo()", "Calling"),
    ("x.foo", ".foo"),
    ("{{ x }}", "{{"),
    ("{% if x %}", "{%"),
    ("range(10)", "Calling"),
    ("query", "query"),
    ("_private", "_private"),
    ("x[1:2]", "Square brackets"),
    ("x[y]", "Square brackets"),
    ("x + 1", "Arithmetic"),
    ("x ~ 'a'", "Arithmetic"),
    ("x | map('upper')", "map"),
    ("x | attr('y')", "attr"),
    ("x is callable", "callable"),
    ("x | default(*y)", "unpacked"),
    ("x if", "not a Jinja expression"),
    ("x }} {{ y", "}}"),
    ("", "Give a Jinja expression"),
    ("x" * 2001, "at most"),
]


# =============================================================================
# Helpers
# =============================================================================

def program(name: str) -> str:
    found = shutil.which(name)
    if found is None:
        pytest.skip(f"{name} is not installed")
    return found


def environment(tmp_path: Path) -> dict[str, str]:
    return {**os.environ, "HOME": str(tmp_path), "ANSIBLE_NOCOLOR": "1",
            "ANSIBLE_LOCAL_TEMP": str(tmp_path / "tmp")}


def ansible_list(tmp_path: Path, paths: list[str], export: bool = False,
                 limit: str = "") -> dict[str, Any]:
    command = [program("ansible-inventory"), "--list", *(["--export"] if export else []),
               *(["--limit", limit] if limit else []),
               *(item for path in paths for item in ("-i", path))]
    done = subprocess.run(command, capture_output=True, text=True, check=True,
                          env=environment(tmp_path))
    return json.loads(done.stdout)


def ruled(tmp_path: Path, rules: str = RULES, inventory: str = INVENTORY,
          ) -> tuple[Any, Path]:
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", "name: Web\n")
    write(root, "orgs/web/inventories/ruled/inventory.yml", inventory)
    write(root, "orgs/web/inventories/ruled/hosts/hosts.yml", HOSTS)
    # A variable only a group_vars file sets, which the rules read (use_vars_plugins).
    write(root, "orgs/web/inventories/ruled/hosts/group_vars/web.yml", "rack: r1\n")
    write(root, "orgs/web/inventories/ruled/groups.yml", GROUPS)
    write(root, "orgs/web/inventories/ruled/rules.yml", rules)
    return load_config(root), root


def problems_of(config: Any) -> list[str]:
    return [f"{problem.file}: {problem.message}" for problem in config.problems]


class Runner:
    """Lists inventories as the runner does, with Ansible as a process (no containers)."""

    def __init__(self, tmp_path: Path, paths: InventoryPaths) -> None:
        self.tmp_path, self.paths = tmp_path, paths
        self.count = 0

    def list_inventory(self, organization: Organization, slug: str, export: bool,
                       source: str = "", report: dict[str, Any] | None = None,
                       use_saved: bool = False, saved_only: bool = False,
                       own_vars: bool = False, sources: tuple[str, ...] = (),
                       ) -> dict[str, Any] | str:
        self.count += 1
        private = self.tmp_path / f"private-{threading.get_ident()}-{self.count}"
        private.mkdir()
        env = environment(self.tmp_path)
        inventory = organization.inventories[slug]
        if sources:
            found = self.paths.some_paths(organization, inventory, list(sources), private, env,
                                          use_saved, saved_only)
        elif source:
            found = self.paths.source_paths(organization, inventory, source, private, env,
                                            use_saved)
        else:
            found = self.paths.paths(organization, [slug], private, env, use_saved=use_saved,
                                     saved_only=saved_only)
        if report is not None:
            report["paths"] = found
        command = [program("ansible-inventory"), "--list", *(["--export"] if export else []),
                   *(item for path in found for item in ("-i", path))]
        done = subprocess.run(command, capture_output=True, text=True, check=False,
                              env={**env, **({"ANSIBLE_VARS_ENABLED": ""} if own_vars else {})})
        if done.returncode != 0:
            return done.stderr.strip().splitlines()[-1]
        return json.loads(done.stdout)


# =============================================================================
# Tests: the allowlist
# =============================================================================

@pytest.mark.parametrize("expression", ACCEPTED)
def test_expressions_on_the_allowlist_are_accepted(expression: str) -> None:
    assert expression_problem(expression) == ""


@pytest.mark.parametrize(("expression", "said"), REFUSED)
def test_anything_else_is_refused(expression: str, said: str) -> None:
    assert said in expression_problem(expression)


def test_a_rules_file_is_a_constructed_config_and_nothing_more() -> None:
    assert rules_problems(RULES) == []
    assert rules_problems("plugin: constructed\nkeyed_groups:\n  - key: tier\n"
                          "    prefix: tier\nuse_vars_plugins: false\n") == []
    assert rules_problems("plugin: amazon.aws.aws_ec2\n") == [
        "plugin: must be ansible.builtin.constructed."]
    assert rules_problems(RULES + "use_vars_plugins: true\n") == []
    assert "use_vars_plugins" in rules_problems(RULES + "use_vars_plugins: yes please\n")[0]
    assert "“cache”" in rules_problems(RULES + "cache: true\n")[0]
    assert rules_problems(RULES.replace("(env == 'prod')", "lookup('pipe', 'id')")) == [
        "groups.production: Calling something is not allowed; use a filter (| lower) or a "
        "test (is match)."]
    assert "keyed_groups, entry 1" in rules_problems(
        "plugin: constructed\nkeyed_groups:\n  - key: x.__class__\n")[0]
    assert "“bad name”" in rules_problems("plugin: constructed\ngroups:\n  bad name: x\n")[0]
    assert "Anchors" in rules_problems("plugin: constructed\ngroups:\n  a: &x y\n  b: *x\n")[0]
    assert "not valid YAML" in rules_problems("plugin: [\n")[0]
    assert rules_problems("- a\n") == [
        "Give plugin: ansible.builtin.constructed, then groups: and compose:."]
    many = "plugin: constructed\ngroups:\n" + "".join(f"  g{n}: x\n" for n in range(201))
    assert "at most 200" in rules_problems(many)[0]


# =============================================================================
# Tests: the config
# =============================================================================

def test_rules_and_a_groups_file_load_as_sources(tmp_path: Path) -> None:
    config, _ = ruled(tmp_path)
    assert problems_of(config) == []
    inventory = config.organizations["web"].inventories["ruled"]
    assert inventory.kind == "files"
    assert [(source.kind, source.files or source.rules) for source in inventory.sources] == [
        ("files", "hosts"), ("files", "groups.yml"), ("rules", "rules.yml")]
    kinds = {file.path: file.kind for file in config.files}
    assert kinds["orgs/web/inventories/ruled/groups.yml"] == "inventory file"
    assert kinds["orgs/web/inventories/ruled/rules.yml"] == "inventory file"


def test_rules_that_fail_the_allowlist_are_a_problem_of_their_file(tmp_path: Path) -> None:
    config, _ = ruled(tmp_path, RULES.replace("(env == 'prod')", "env.__class__"))
    assert problems_of(config) == ["orgs/web/inventories/ruled/rules.yml: groups.production: "
                                   "“__” is not allowed in an expression."]
    found = next(problem for problem in config.problems)
    assert found.line == 7
    # The organization keeps loading as it last did, as with any other problem.
    assert "web" not in config.organizations


@pytest.mark.parametrize(("inventory", "said"), [
    (INVENTORY.replace("rules.yml", "missing.yml"), "are not there yet"),
    (INVENTORY.replace("rules.yml", "../rules.yml"), "is not a YAML file"),
    (INVENTORY.replace("rules.yml", "rules.ini"), "is not a YAML file"),
    ("name: Ruled\nsources:\n  - name: Rules\n    rules: rules.yml\n  - name: Hosts\n"
     "    files: hosts\n", "put this source after those"),
    ("name: Ruled\nsources:\n  - name: Rules\n    rules: rules.yml\n    files: hosts\n",
     "Give one of files, project, inventory or rules"),
])
def test_rules_sources_that_cannot_work_are_problems(tmp_path: Path, inventory: str,
                                                     said: str) -> None:
    config, _ = ruled(tmp_path, inventory=inventory)
    assert any(said in message for message in problems_of(config)), problems_of(config)


# =============================================================================
# Tests: runs
# =============================================================================

def test_runs_get_the_checked_rules_after_the_sources_saved_or_not(tmp_path: Path) -> None:
    config, root = ruled(tmp_path)
    organization = config.organizations["web"]
    paths = InventoryPaths(root, ProjectFiles(tmp_path / "state"))
    private = tmp_path / "private"
    private.mkdir()
    folder = root / "orgs/web/inventories/ruled"
    every = paths.paths(organization, ["ruled"], private, {})
    assert every[:2] == [str((folder / "hosts").resolve()), str((folder / "groups.yml").resolve())]
    # The rules as checked, where Ansible reads them: never the file again after the check.
    assert every[2] == str(private / "rules-ruled-2.yml")
    assert Path(every[2]).read_text() == RULES
    # Saved copies stand for the others; the rules are the file each time, read or not.
    store = InventoryStore(tmp_path / "state", None)
    paths.saved_file = store.saved_file
    assert paths.paths(organization, ["ruled"], private, {}, use_saved=True,
                       saved_only=True) == [str(private / "rules-ruled-2.yml")]
    for source in organization.inventories["ruled"].sources[:2]:
        saved = store.saved_file("web", "ruled", source)
        saved.parent.mkdir(parents=True, exist_ok=True)
        saved.write_text('{"all": {"children": ["ungrouped"]}}')
    with_saved = paths.paths(organization, ["ruled"], private, {}, use_saved=True,
                             saved_only=True)
    assert [Path(path).name for path in with_saved] == [
        "saved-ruled-0", "saved-ruled-1", "rules-ruled-2.yml"]
    # Changed behind Antsible's back (after the config was checked): refused at the run.
    (folder / "rules.yml").write_text(RULES.replace("(env == 'prod')", "lookup('pipe', 'id')"))
    with pytest.raises(InventoryFailed, match=r"are refused: groups\.production: Calling"):
        paths.paths(organization, ["ruled"], private, {}, use_saved=True)
    (folder / "rules.yml").unlink()
    with pytest.raises(InventoryFailed, match="not a file in its folder"):
        paths.paths(organization, ["ruled"], private, {})


def test_rules_listing_is_what_they_add() -> None:
    before = {"web": {"hosts": ["web1"]}, "_meta": {"hostvars": {"web1": {"a": 1}}}}
    after  = {"web": {"hosts": ["web1", "web2"]}, "new": {"hosts": ["web1"]},
              "all": {"children": ["web", "new"]},
              "_meta": {"hostvars": {"web1": {"a": 1, "b": 2}, "web2": {}}}}
    effective, exported = rules_added(before, before, after, after)
    assert effective == {"_meta": {"hostvars": {"web1": {"b": 2}}}}
    assert exported == {"web": {"hosts": ["web2"], "children": []},
                        "new": {"hosts": ["web1"], "children": []},
                        "all": {"hosts": [], "children": ["web", "new"]},
                        "_meta": {"hostvars": {"web1": {"b": 2}}}}


def test_the_page_shows_what_the_rules_add_and_runs_get_their_groups(tmp_path: Path) -> None:
    config, root = ruled(tmp_path)
    organization = config.organizations["web"]
    paths = InventoryPaths(root, ProjectFiles(tmp_path / "state"))
    store = InventoryStore(tmp_path / "state", Runner(tmp_path, paths))
    paths.saved_file = store.saved_file
    store.ready_for_use(organization, ["ruled"])
    inventory = organization.inventories["ruled"]
    saved = store.saved("web", inventory)
    # Rules need no read before a run; the others' reads read them after.
    assert [(entry["name"], entry["state"]) for entry in saved["sources"]] == [
        ("Hosts", "synced"), ("Groups", "synced"), ("Rules", "synced")]
    rules = saved["sources"][2]
    assert rules["host_count"] == 3
    hosts = {host["name"]: host for host in saved["hosts"]}
    assert set(hosts) == {"web1", "web2", "db1", "extra1"}
    assert sorted(hosts["web1"]["groups"]) == ["production", "web", "webs"]
    assert sorted(hosts["web2"]["groups"]) == ["picked", "web", "webs"]
    assert hosts["web1"]["vars"]["role"] == "front"
    # A variable a rule keeps when nothing matches, and one it leaves unset.
    assert hosts["web2"]["vars"]["role"] == "front"
    assert "role" not in hosts["db1"]["vars"]
    assert hosts["extra1"]["vars"]["site"] == "east"
    assert hosts["web1"]["vars"]["zone"] == "R1" and "zone" not in hosts["db1"]["vars"]
    assert hosts["web1"]["sources"] == ["Hosts", "Rules"]
    assert hosts["db1"]["sources"] == ["Hosts", "Groups"]
    assert saved["groups"]["webs"]["hosts"] == ["web1", "web2"]
    # A run (saved copies, then the rules) can be limited to a group the rules made.
    private = tmp_path / "run"
    private.mkdir()
    run = paths.paths(organization, ["ruled"], private, environment(tmp_path), use_saved=True)
    limited = ansible_list(tmp_path, run, limit="production")
    assert set(limited["_meta"]["hostvars"]) == {"web1"}
    # Ansible 2.19 and later mark what a rule worked out as never to template again.
    assert limited["_meta"]["hostvars"]["web1"]["role"] in ("front", {"__ansible_unsafe": "front"})
    assert limited["_meta"]["hostvars"]["web1"]["zone"] in ("R1", {"__ansible_unsafe": "R1"})
    # Reading another source again reads the rules again, with the change.
    (root / "orgs/web/inventories/ruled/hosts/hosts.yml").write_text(
        HOSTS.replace("env: test", "env: prod"))
    store.sync(organization, "ruled", "Hosts")
    for _ in range(500):
        saved = store.saved("web", inventory)
        if saved["state"] != "syncing":
            break
        threading.Event().wait(0.02)
    assert sorted(saved["groups"]["production"]["hosts"]) == ["web1", "web2"]
