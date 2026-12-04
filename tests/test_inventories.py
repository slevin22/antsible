"""Inventories: their own hosts, a project's file, filtered and combined, as a run gets them."""

# =============================================================================
# Imports
# =============================================================================

import json
import os
import shutil
import subprocess

from pathlib import Path

import pytest

from antsible.config.kinds    import HOST_PATTERN
from antsible.config.loader   import load_config
from antsible.config.model    import Config
from antsible.config.survey   import LIMIT
from antsible.inventories     import (InventoryFailed, InventoryPaths, collections_for,
                                      credentials_for)
from antsible.inventory_store import HIDDEN, hosts_of, shown_vars
from antsible.projects        import ProjectFiles

from test_config import write


# =============================================================================
# Constants
# =============================================================================

HOSTS = """\
all:
  children:
    web:
      hosts:
        web1: { ansible_host: 10.0.0.1 }
        web2: {}
    db:
      hosts:
        db1: {}
"""

PROD = "prod:\n  hosts:\n    web1: {}\n    db1: {}\n"
TEMPLATE = "name: Deploy\nplaybook: site.yml\ninventories: [{names}]\n"


# =============================================================================
# Helpers
# =============================================================================

def load(tmp_path: Path, extra: dict[str, str] | None = None) -> tuple[Config, Path]:
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", "name: Web\n")
    write(root, "orgs/web/credentials.yml", "credentials:\n  cloud: { kind: token }\n")
    write(root, "orgs/web/projects/site/project.yml", "name: Site\nrepository: { path: /srv }\n")
    write(root, "orgs/web/inventories/main/inventory.yml", "name: Main\ncredentials: [cloud]\n")
    write(root, "orgs/web/inventories/main/hosts/hosts.yml", HOSTS)
    write(root, "orgs/web/inventories/main/hosts/group_vars/web.yml", "http_port: 8080\n")
    write(root, "orgs/web/inventories/prod/inventory.yml", "name: Prod\n")
    write(root, "orgs/web/inventories/prod/hosts/prod.yml", PROD)
    write(root, "orgs/web/inventories/prod-web/inventory.yml",
          "name: Production web\nfrom: everything\nlimit: web:&prod\n")
    write(root, "orgs/web/inventories/everything/inventory.yml",
          "name: Everything\ncombine: [main, prod]\n")
    for path, text in (extra or {}).items():
        write(root, path, text)
    return load_config(root), root


def listing(paths: list[str]) -> dict:
    program = shutil.which("ansible-inventory")
    if program is None:
        pytest.skip("ansible-inventory is not installed")
    done = subprocess.run([program, "--list", *(item for path in paths for item in ("-i", path))],
                          capture_output=True, text=True, check=True,
                          env={**os.environ, "ANSIBLE_NOCOLOR": "1"})
    return json.loads(done.stdout)


def hosts_in(found: dict) -> set[str]:
    return {host for name, group in found.items() if name != "_meta"
            for host in group.get("hosts", [])}


# =============================================================================
# Tests
# =============================================================================

def test_inventories_load_with_their_kinds(tmp_path: Path) -> None:
    config, _ = load(tmp_path)
    assert config.problems == []
    found = config.organizations["web"].inventories
    assert {slug: item.kind for slug, item in found.items()} == {
        "main": "files", "prod": "files", "prod-web": "filtered", "everything": "combined"}
    files = {file.path: file.kind for file in config.files}
    assert files["orgs/web/inventories/main/hosts/hosts.yml"] == "inventory file"


@pytest.mark.parametrize(("path", "text", "message"), [
    ("orgs/web/inventories/a/inventory.yml", "name: A\ncombine: [a, main]\n", "from itself"),
    ("orgs/web/inventories/a/inventory.yml", "name: A\ncombine: [b, main]\n",
     "no inventory “b”"),
    ("orgs/web/inventories/a/inventory.yml", "name: A\nfrom: main\n", "needs a limit"),
    ("orgs/web/inventories/a/inventory.yml", "name: A\nfrom: main\nlimit: x\ncombine: [main]\n",
     "not from and combine"),
    ("orgs/web/inventories/a/inventory.yml", "name: A\ncredentials: [nope]\n",
     "no credential “nope”"),
    ("orgs/web/inventories/a/inventory.yml", "name: A\nsource: { project: nope, path: x }\n",
     "no project “nope”"),
    ("orgs/web/projects/site/templates/t.yml",
     "name: T\nplaybook: site.yml\ninventory: hosts.yml\ninventories: [main]\n", "not both"),
    ("orgs/web/projects/site/templates/t.yml", TEMPLATE.format(names="nowhere"),
     "no inventory “nowhere”"),
])
def test_bad_inventories_are_reported(tmp_path: Path, path: str, text: str,
                                      message: str) -> None:
    config, _ = load(tmp_path, {path: text})
    found = [problem.message for problem in config.problems]
    assert any(message in item for item in found), found


def test_circles_between_inventories_are_reported(tmp_path: Path) -> None:
    config, _ = load(tmp_path, {
        "orgs/web/inventories/a/inventory.yml": "name: A\ncombine: [b, main]\n",
        "orgs/web/inventories/b/inventory.yml": "name: B\ncombine: [a, main]\n"})
    assert any("circle" in problem.message for problem in config.problems)


def test_credentials_come_through_what_an_inventory_is_made_from(tmp_path: Path) -> None:
    config, _ = load(tmp_path)
    assert credentials_for(config.organizations["web"], ["prod-web"]) == ["cloud"]


def test_collections_come_through_what_an_inventory_is_made_from(tmp_path: Path) -> None:
    config, _ = load(tmp_path, {
        "orgs/web/library.yml": "collections:\n  community.proxmox: { version: 1.3.0 }\n",
        "orgs/web/inventories/prod/inventory.yml": "name: Prod\ncollections: [community.proxmox]\n",
    })
    assert config.problems == []
    assert collections_for(config.organizations["web"], ["prod-web"]) == ["community.proxmox"]
    assert collections_for(config.organizations["web"], ["main"]) == []


def test_an_inventory_names_only_collections_in_the_library(tmp_path: Path) -> None:
    config, _ = load(tmp_path, {
        "orgs/web/inventories/prod/inventory.yml": "name: Prod\ncollections: [community.proxmox]\n",
    })
    assert any("community.proxmox" in problem.message and "library" in problem.message
               for problem in config.problems)


def test_a_run_gets_combined_and_filtered_hosts(tmp_path: Path) -> None:
    config, root = load(tmp_path)
    organization = config.organizations["web"]
    resolver = InventoryPaths(root, ProjectFiles(tmp_path / "state"))
    private = tmp_path / "private"
    private.mkdir()
    env = {**os.environ, "HOME": str(tmp_path), "ANSIBLE_LOCAL_TEMP": str(tmp_path / "tmp")}
    combined = resolver.paths(organization, ["everything"], private, env)
    assert len(combined) == 2
    everything = listing(combined)
    assert hosts_in(everything) == {"web1", "web2", "db1"}

    filtered = resolver.paths(organization, ["prod-web"], private, env)
    assert filtered[0].startswith(str(private))
    hosts = listing(filtered)
    assert hosts_in(hosts) == {"web1"}
    assert hosts["_meta"]["hostvars"]["web1"]["http_port"] == 8080


def test_an_inventory_with_no_hosts_says_so(tmp_path: Path) -> None:
    config, root = load(tmp_path, {"orgs/web/inventories/empty/inventory.yml": "name: Empty\n"})
    resolver = InventoryPaths(root, ProjectFiles(tmp_path / "state"))
    with pytest.raises(InventoryFailed, match="no hosts"):
        resolver.paths(config.organizations["web"], ["empty"], tmp_path, {})


def test_listings_show_groups_effective_vars_and_hide_secrets() -> None:
    effective = {"_meta": {"hostvars": {"web1": {"http_port": 8080, "db_password": "x"}}},
                 "all": {"children": ["ungrouped", "web"]}, "web": {"hosts": ["web1", "web2"]},
                 "prod": {"children": ["web"]}}
    exported = {"all": {"children": ["prod", "ungrouped"]},
                "prod": {"children": ["web"], "vars": {"tier": "prod", "api_token": "y"}},
                "web": {"hosts": ["web1", "web2"], "vars": {"http_port": 8080}}}
    found = hosts_of(effective, exported)
    web1 = next(host for host in found["hosts"] if host["name"] == "web1")
    assert web1["groups"] == ["web", "prod"]
    assert web1["vars"] == {"http_port": 8080, "db_password": HIDDEN}
    assert found["groups"]["prod"]["vars"] == {"tier": "prod", "api_token": HIDDEN}
    assert {host["name"] for host in found["hosts"]} == {"web1", "web2"}


def test_vault_values_are_hidden() -> None:
    assert shown_vars({"x": {"__ansible_vault": "$ANSIBLE_VAULT;1.1"}}) == {"x": HIDDEN}


def test_a_hosts_file_that_is_not_yaml_is_reported(tmp_path: Path) -> None:
    config, _ = load(tmp_path, {"orgs/web/inventories/main/hosts/extra.yml": "web: [unclosed\n"})
    assert any("not valid YAML" in problem.message for problem in config.problems)


def test_an_inventory_read_sees_only_the_projects_its_sources_are_in(tmp_path: Path) -> None:
    from antsible.running.preparation import source_projects
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", "name: Web\n")
    for name in ("site", "other", "third"):
        write(root, f"orgs/web/projects/{name}/project.yml",
              f"name: {name}\nrepository: {{ path: /tmp }}\n")
    write(root, "orgs/web/inventories/cloud/inventory.yml",
          "name: Cloud\nsource: { project: site, path: inv.yml }\n")
    write(root, "orgs/web/inventories/prod/inventory.yml", "name: Prod\nfrom: cloud\nlimit: prod\n")
    write(root, "orgs/web/inventories/local/inventory.yml", "name: Local\n")
    write(root, "orgs/web/inventories/local/hosts/hosts.yml", "all:\n  hosts:\n    web1: {}\n")
    write(root, "orgs/web/inventories/all/inventory.yml", "name: All\ncombine: [prod, local]\n")
    config = load_config(root)
    assert config.problems == []
    organization = config.organizations["web"]
    assert source_projects(organization, "cloud") == {"site"}
    assert source_projects(organization, "all") == {"site"}
    assert source_projects(organization, "local") == set()


# =============================================================================
# Tests: limits
# =============================================================================

@pytest.mark.parametrize("limit", ["@/etc/hosts", "-web", "@web,db"])
def test_a_limit_may_not_start_with_at_or_dash(limit: str) -> None:
    assert LIMIT.check(limit, ("limit",))
    assert HOST_PATTERN.check(limit, ("limit",))


@pytest.mark.parametrize("limit", ["  @/etc/hosts", "\t-web"])
def test_a_host_pattern_may_not_start_with_at_or_dash_after_whitespace(limit: str) -> None:
    assert HOST_PATTERN.check(limit, ("limit",))


@pytest.mark.parametrize("limit", ["web:&prod", "!db", "~web.*", "a-b,c@d", "{{ survey.where }}"])
def test_ordinary_limits_and_host_patterns_pass(limit: str) -> None:
    assert LIMIT.check(limit, ("limit",)) == []
    assert HOST_PATTERN.check(limit, ("limit",)) == []
