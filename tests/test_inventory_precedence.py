"""Saved and filtered inventories keep Ansible's variable precedence: a run (and the Inventory
page) gets the values Ansible gives reading the sources themselves. Needs Ansible installed."""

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
from antsible.config.model    import InventorySource, Organization
from antsible.inventories     import OWN_VARS_ONLY, InventoryPaths
from antsible.inventory_store import InventoryStore
from antsible.projects        import ProjectFiles

from test_config import write


# =============================================================================
# Constants
# =============================================================================

# Inline variables, the inventory's group_vars/ and host_vars/, and a playbook's group_vars/all:
# each level Ansible ranks differently.
HOSTS = """\
all:
  vars: { zone: inline-all }
  children:
    web:
      vars: { x: inline-web, tier: inline-web }
      hosts:
        web1: { own: inline-host, shared: inline-host }
        web2: {}
      children:
        edge:
          vars: { tier: inline-edge }
          hosts:
            web2: {}
    db:
      hosts:
        db1: {}
"""
GROUP_VARS = {"all.yml": "x: file-all\nzone: file-all\n",
              "web.yml": "http_port: 8443\n",
              "db.yml": "http_port: 5432\n"}
HOST_VARS = {"web1.yml": "shared: file-host\n"}
SECOND = ("[web]\nweb1 shared=second-inline\nweb3\n\n[web:vars]\ntier=second\n\n"
          "[all:vars]\nzone=second\n")
PLAY = ("- hosts: all\n  gather_facts: false\n  connection: local\n  tasks:\n"
        "    - copy:\n        dest: \"{{ out }}/{{ inventory_hostname }}\"\n"
        "        content: \"{{ http_port | default('-') }} {{ x | default('-') }}"
        " {{ tier | default('-') }} {{ zone }} {{ shared | default('-') }}\"\n")


# =============================================================================
# Helpers
# =============================================================================

def program(name: str) -> str:
    found = shutil.which(name)
    if found is None:
        pytest.skip(f"{name} is not installed")
    return found


def environment(tmp_path: Path, **extra: str) -> dict[str, str]:
    return {**os.environ, "HOME": str(tmp_path), "ANSIBLE_NOCOLOR": "1",
            "ANSIBLE_LOCAL_TEMP": str(tmp_path / "tmp"), **extra}


def ansible_list(tmp_path: Path, paths: list[str], export: bool = False, own: bool = False,
                 limit: str = "") -> dict[str, Any]:
    command = [program("ansible-inventory"), "--list", *(["--export"] if export else []),
               *(["--limit", limit] if limit else []),
               *(item for path in paths for item in ("-i", path))]
    done = subprocess.run(command, capture_output=True, text=True, check=True,
                          env=environment(tmp_path, **(OWN_VARS_ONLY if own else {})))
    return json.loads(done.stdout)


def values(tmp_path: Path, paths: list[str]) -> dict[str, str]:
    """What a playbook (with its own group_vars/all.yml) sees on each host."""
    play = tmp_path / "play"
    write(play, "group_vars/all.yml", "http_port: 80\nx: play-all\n")
    write(play, "p.yml", PLAY)
    out = tmp_path / f"out-{len(list(tmp_path.glob('out-*')))}"
    out.mkdir()
    subprocess.run([program("ansible-playbook"), "-e", f"out={out}",
                    *(item for path in paths for item in ("-i", path)), str(play / "p.yml")],
                   capture_output=True, text=True, check=True, env=environment(tmp_path))
    return {path.name: path.read_text() for path in sorted(out.iterdir())}


def setup(tmp_path: Path) -> tuple[Organization, Path]:
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", "name: Web\n")
    write(root, "orgs/web/inventories/main/inventory.yml", "name: Main\n")
    write(root, "orgs/web/inventories/main/hosts/hosts.yml", HOSTS)
    for name, text in GROUP_VARS.items():
        write(root, f"orgs/web/inventories/main/hosts/group_vars/{name}", text)
    for name, text in HOST_VARS.items():
        write(root, f"orgs/web/inventories/main/hosts/host_vars/{name}", text)
    write(root, "orgs/web/inventories/two/inventory.yml",
          "name: Two\nsources:\n  - { name: Main, files: hosts }\n"
          "  - { name: Second, files: second.ini }\n")
    inventories = root / "orgs/web/inventories"
    shutil.copytree(inventories / "main/hosts", inventories / "two/hosts")
    write(root, "orgs/web/inventories/two/second.ini", SECOND)
    write(root, "orgs/web/inventories/webs/inventory.yml",
          "name: Webs\nfrom: two\nlimit: \"web:!edge\"\n")
    config = load_config(root)
    assert config.problems == []
    return config.organizations["web"], root


class Saved:
    """Where the store keeps each source's own listing, filled as a read would fill it."""

    def __init__(self, tmp_path: Path, organization: Organization, paths: InventoryPaths) -> None:
        self.folder = tmp_path / "saved"
        self.folder.mkdir()
        for slug in ("main", "two"):
            inventory = organization.inventories[slug]
            for source in inventory.sources:
                origin = paths.source_paths(organization, inventory, source.name,
                                            tmp_path, environment(tmp_path))
                self.file(slug, source).write_text(json.dumps(
                    ansible_list(tmp_path, origin, export=True, own=True)))

    def file(self, slug: str, source: InventorySource) -> Path:
        return self.folder / f"{slug}-{source.name}.json"

    def __call__(self, _organization: str, slug: str, source: InventorySource) -> Path:
        return self.file(slug, source)


class Runner:
    """Lists inventories as the runner does, with Ansible as a process (no containers)."""

    def __init__(self, tmp_path: Path, paths: InventoryPaths) -> None:
        self.tmp_path, self.paths = tmp_path, paths

    def list_inventory(self, organization: Organization, slug: str, export: bool,
                       source: str = "", report: dict[str, Any] | None = None,
                       use_saved: bool = False, saved_only: bool = False,
                       own_vars: bool = False) -> dict[str, Any] | str:
        private = self.tmp_path / f"private-{threading.get_ident()}-{len(source)}"
        shutil.rmtree(private, ignore_errors=True)
        private.mkdir()
        env = environment(self.tmp_path)
        inventory = organization.inventories[slug]
        found = (self.paths.source_paths(organization, inventory, source, private, env,
                                         use_saved) if source else
                 self.paths.paths(organization, [slug], private, env, use_saved=use_saved,
                                  saved_only=saved_only))
        if report is not None:
            report["paths"] = found
        return ansible_list(self.tmp_path, found, export=export, own=own_vars)


# =============================================================================
# Tests
# =============================================================================

def test_a_saved_copy_gives_a_run_what_the_source_gives(tmp_path: Path) -> None:
    organization, root = setup(tmp_path)
    paths = InventoryPaths(root, ProjectFiles(tmp_path / "state"))
    paths.saved_file = Saved(tmp_path, organization, paths)
    private = tmp_path / "private"
    private.mkdir()
    for slug in ("main", "two"):
        source = paths.paths(organization, [slug], private, environment(tmp_path))
        saved  = paths.paths(organization, [slug], private, environment(tmp_path), use_saved=True)
        assert all(path.startswith(str(private)) for path in saved)
        # Every level in its place: the inventory's group_vars/web.yml over the playbook's
        # group_vars/all.yml, its group_vars/all.yml over inline groups, host_vars/ over inline
        # host variables, later sources over earlier ones.
        assert values(tmp_path, saved) == values(tmp_path, source)
        assert ansible_list(tmp_path, saved)["_meta"] == ansible_list(tmp_path, source)["_meta"]
    assert values(tmp_path, paths.paths(organization, ["main"], private, environment(tmp_path),
                                        use_saved=True))["web1"].startswith("8443 play-all")


def test_a_filtered_inventory_keeps_its_hosts_variables(tmp_path: Path) -> None:
    organization, root = setup(tmp_path)
    paths = InventoryPaths(root, ProjectFiles(tmp_path / "state"))
    private = tmp_path / "private"
    private.mkdir()
    asked: list[list[str]] = []

    def ask(command: list[str], env: dict[str, str]) -> subprocess.CompletedProcess[str]:
        asked.append(command)
        return subprocess.run(command, env=env, capture_output=True, text=True, check=False)
    base     = paths.paths(organization, ["two"], private, environment(tmp_path))
    filtered = paths.paths(organization, ["webs"], private, environment(tmp_path), ask=ask)
    # Ansible filtered through ``ask`` alone (where a read or run runs it), and only there.
    assert len(asked) == 1 and "--limit" in asked[0]
    wanted = ansible_list(tmp_path, base, limit="web:!edge")["_meta"]["hostvars"]
    got    = ansible_list(tmp_path, filtered)["_meta"]["hostvars"]
    assert set(got) == {"web1", "web3"} and got == wanted
    # Saved copies are filtered the same way.
    paths.saved_file = Saved(tmp_path, organization, paths)
    from_saved = paths.paths(organization, ["webs"], private, environment(tmp_path),
                             use_saved=True, ask=ask)
    assert ansible_list(tmp_path, from_saved)["_meta"]["hostvars"] == wanted


def test_the_page_shows_the_variables_ansible_gives_for_several_sources(tmp_path: Path) -> None:
    organization, root = setup(tmp_path)
    paths = InventoryPaths(root, ProjectFiles(tmp_path / "state"))
    store = InventoryStore(tmp_path / "state", Runner(tmp_path, paths))
    paths.saved_file = store.saved_file
    store.ready_for_use(organization, ["two"])
    saved = store.saved("web", organization.inventories["two"])
    assert [entry["state"] for entry in saved["sources"]] == ["synced", "synced"]
    real = ansible_list(tmp_path, paths.paths(organization, ["two"], tmp_path,
                                              environment(tmp_path)))["_meta"]["hostvars"]
    shown = {host["name"]: host["vars"] for host in saved["hosts"]}
    assert set(shown) == {"web1", "web2", "web3", "db1"}
    assert {host: shown[host] for host in real} == real
    # Each source's own listing shows its group_vars/ on its groups, as Ansible exports them.
    main = ansible_list(tmp_path, [str(root / "orgs/web/inventories/two/hosts")], export=True)
    assert saved["groups"]["db"]["vars"]["http_port"] == main["db"]["vars"]["http_port"]
