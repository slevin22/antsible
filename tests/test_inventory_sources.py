"""Inventories of several sources: the file format (and the older one-source forms read as
sources), each source's paths, reading sources alone or together, and the merged host list."""

# =============================================================================
# Imports
# =============================================================================

import json
import os
import threading

from pathlib import Path
from typing  import Any

import pytest

from antsible.config.model    import InventorySource, Organization
from antsible.inventories     import InventoryFailed, InventoryPaths, credentials_for
from antsible.inventory_store import (FAILED, NEVER, SYNCED, InventoryStore, listing_of,
                                      merged)
from antsible.projects        import ProjectFiles

from test_inventories import hosts_in, listing, load


# =============================================================================
# Constants
# =============================================================================

SEVERAL = """\
name: Several
credentials: [cloud]
sources:
  - name: Racks
    files: racks
  - name: Prod web
    inventory: everything
    limit: web:&prod
  - name: Main
    inventory: main
"""

RACKS = "racks:\n  hosts:\n    pdu1: {}\n    web1: { rack: 3 }\n"


# =============================================================================
# Helpers
# =============================================================================

def several(tmp_path: Path, text: str = SEVERAL) -> tuple[Organization, Path]:
    config, root = load(tmp_path, {"orgs/web/inventories/several/inventory.yml": text,
                                   "orgs/web/inventories/several/racks/hosts.yml": RACKS})
    assert config.problems == []
    return config.organizations["web"], root


class Listings:
    """Stands in for the runner: each source's listing, or why it could not be read."""

    def __init__(self, answers: dict[str, Any]) -> None:
        self.answers = answers
        self.asked: list[str] = []
        self.gate = threading.Event()
        self.gate.set()

    def list_inventory(self, _organization: Any, _slug: str, export: bool,
                       source: str = "") -> dict[str, Any] | str:
        self.gate.wait(5)
        self.asked.append(source)
        return self.answers[source]


def answer(groups: dict[str, Any], hostvars: dict[str, Any]) -> dict[str, Any]:
    return {**groups, "_meta": {"hostvars": hostvars}}


def wait_for(store: InventoryStore, organization: Organization, slug: str) -> dict[str, Any]:
    for _ in range(200):
        saved = store.saved(organization.slug, organization.inventories[slug])
        if saved["state"] != "syncing":
            return saved
        threading.Event().wait(0.02)
    raise AssertionError("still reading")


# =============================================================================
# Tests: the file
# =============================================================================

def test_sources_load_in_order_with_their_kinds(tmp_path: Path) -> None:
    organization, _ = several(tmp_path)
    inventory = organization.inventories["several"]
    assert inventory.kind == "several"
    assert [(source.name, source.kind) for source in inventory.sources] == [
        ("Racks", "files"), ("Prod web", "inventory"), ("Main", "inventory")]
    assert inventory.sources[1].limit == "web:&prod"
    assert inventory.parts == ["everything", "main"]


def test_files_of_an_own_source_are_ansibles_to_read(tmp_path: Path) -> None:
    config, _ = load(tmp_path, {"orgs/web/inventories/several/inventory.yml": SEVERAL,
                                "orgs/web/inventories/several/racks/hosts.yml": RACKS})
    files = {file.path: file.kind for file in config.files}
    assert files["orgs/web/inventories/several/racks/hosts.yml"] == "inventory file"


def test_the_older_forms_are_read_as_one_source_each(tmp_path: Path) -> None:
    config, _ = load(tmp_path, {"orgs/web/inventories/cloud/inventory.yml":
                                "name: Cloud\nsource: { project: site, path: inv.yml }\n"})
    found = config.organizations["web"].inventories
    assert found["main"].sources == (InventorySource(name="Hosts", kind="files", files="hosts"),)
    assert found["cloud"].sources == (InventorySource(name="Project file", kind="project",
                                                      project="site", path="inv.yml"),)
    assert found["prod-web"].sources == (InventorySource(name="everything", kind="inventory",
                                                         inventory="everything",
                                                         limit="web:&prod"),)
    assert [source.inventory for source in found["everything"].sources] == ["main", "prod"]
    assert [item.kind for item in found.values()] == ["source", "combined", "files", "files",
                                                      "filtered"]


@pytest.mark.parametrize(("text", "message"), [
    ("sources:\n  - { name: A, files: hosts }\n  - { name: A, files: more }\n", "used twice"),
    ("sources:\n  - { name: A, files: hosts, inventory: main }\n", "not files and inventory"),
    ("sources:\n  - { name: A }\n", "Give one of files, project or inventory."),
    ("sources:\n  - { name: A, files: hosts, limit: web }\n", "filters another inventory"),
    ("sources:\n  - { name: A, project: site }\n", "needs its path"),
    ("sources:\n  - { name: A, files: inventory.yml }\n", "in the inventory's folder"),
    ("sources:\n  - { name: A, files: ../main/hosts }\n", "in the inventory's folder"),
    ("sources:\n  - { name: A, inventory: nope }\n", "no inventory “nope”"),
    ("sources:\n  - { name: A, inventory: a }\n", "from itself"),
    ("sources:\n  - { name: A, project: nope, path: x }\n", "no project “nope”"),
    ("sources:\n  - { name: A, files: hosts }\nfrom: main\nlimit: x\n",
     "not sources and from"),
])
def test_bad_sources_are_reported(tmp_path: Path, text: str, message: str) -> None:
    config, _ = load(tmp_path, {"orgs/web/inventories/a/inventory.yml": f"name: A\n{text}"})
    found = [problem.message for problem in config.problems]
    assert any(message in item for item in found), found


def test_a_schedule_may_read_one_source(tmp_path: Path) -> None:
    def problems(source: str) -> list[str]:
        config, _ = load(tmp_path, {
            "orgs/web/inventories/several/inventory.yml": SEVERAL,
            "orgs/web/schedules/read.yml": f"name: R\nread: several\nsource: {source}\n"
                                           "every: hour at :15\n"})
        return [problem.message for problem in config.problems]
    assert problems("Racks") == []
    config, _ = load(tmp_path)
    assert config.organizations["web"].schedules["read"].source == "Racks"
    assert any("does not have. Did you mean “Racks”" in item for item in problems("Rack"))


def test_credentials_come_through_sources(tmp_path: Path) -> None:
    organization, _ = several(tmp_path, SEVERAL.replace("credentials: [cloud]\n", ""))
    assert credentials_for(organization, ["several"]) == ["cloud"]


# =============================================================================
# Tests: paths
# =============================================================================

def test_a_run_gets_every_source_in_order_and_one_source_alone(tmp_path: Path) -> None:
    organization, root = several(tmp_path)
    resolver = InventoryPaths(root, ProjectFiles(tmp_path / "state"))
    private = tmp_path / "private"
    private.mkdir()
    env = {**os.environ, "HOME": str(tmp_path), "ANSIBLE_LOCAL_TEMP": str(tmp_path / "tmp")}
    inventory = organization.inventories["several"]
    assert resolver.source_paths(organization, inventory, "Racks", private, env) == [
        str((root / "orgs/web/inventories/several/racks").resolve())]
    assert len(resolver.source_paths(organization, inventory, "Main", private, env)) == 1
    with pytest.raises(InventoryFailed, match="no source"):
        resolver.source_paths(organization, inventory, "Nope", private, env)
    every = resolver.paths(organization, ["several"], private, env)
    assert len(every) == 3 and every[1].startswith(str(private))
    assert hosts_in(listing(every)) == {"pdu1", "web1", "web2", "db1"}


def test_an_own_source_never_leaves_the_inventorys_folder(tmp_path: Path) -> None:
    organization, root = several(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "hosts.yml").write_text(RACKS)
    os.symlink(outside, root / "orgs/web/inventories/several/linked")
    inventory = organization.inventories["several"]
    moved = type(inventory)(**{**inventory.__dict__, "sources": (
        InventorySource(name="Linked", kind="files", files="linked"),)})
    resolver = InventoryPaths(root, ProjectFiles(tmp_path / "state"))
    with pytest.raises(InventoryFailed, match="not in its folder"):
        resolver.source_paths(organization, moved, "Linked", tmp_path, {})


# =============================================================================
# Tests: merging
# =============================================================================

def test_merged_hosts_follow_ansibles_precedence_and_say_where_they_came_from() -> None:
    first = listing_of(
        answer({"web": {"hosts": ["web1"], "vars": {"port": 80, "tier": "a"}}},
               {"web1": {"port": 80, "tier": "a", "own": "first"}}),
        answer({"all": {"children": ["web"], "vars": {"zone": "eu"}},
                "web": {"hosts": ["web1"], "vars": {"port": 80, "tier": "a"}}},
               {"web1": {"own": "first"}}))
    second = listing_of(
        answer({"web": {"hosts": ["web1", "web2"]}}, {}),
        answer({"all": {"children": ["web", "ungrouped"]},
                "web": {"hosts": ["web1", "web2"], "vars": {"tier": "b", "own": "group"}},
                "ungrouped": {"hosts": ["db1"]}},
               {"web2": {"api_token": "secret"}}))
    found = merged([("First", first), ("Second", second)])
    hosts = {host["name"]: host for host in found["hosts"]}
    assert set(hosts) == {"web1", "web2", "db1"}
    assert hosts["web1"]["sources"] == ["First", "Second"]
    assert hosts["db1"]["sources"] == ["Second"]
    # The later source's group variable wins; the host's own still beats any group's.
    assert hosts["web1"]["vars"] == {"zone": "eu", "port": 80, "tier": "b", "own": "first"}
    assert hosts["web2"]["vars"]["api_token"] == "(hidden)"
    assert hosts["web1"]["groups"] == ["web"]
    assert found["groups"]["web"]["hosts"] == ["web1", "web2"]


def test_deeper_groups_win_and_priority_orders_groups_of_one_depth() -> None:
    exported = {"all": {"children": ["prod"]},
                "prod": {"children": ["web"], "vars": {"x": "prod", "y": "prod"}},
                "web": {"hosts": ["web1"], "vars": {"x": "web"}},
                "late": {"hosts": ["web1"], "vars": {"y": "late",
                                                     "ansible_group_priority": 5}}}
    found = merged([("A", listing_of(answer({}, {}), exported)),
                    ("B", listing_of(answer({}, {}), {"all": {}}))])
    web1 = found["hosts"][0]["vars"]
    assert (web1["x"], web1["y"]) == ("web", "late")


# =============================================================================
# Tests: reading
# =============================================================================

def test_sources_are_read_alone_or_together(tmp_path: Path) -> None:
    organization, _ = several(tmp_path)
    racks = answer({"racks": {"hosts": ["pdu1", "web1"]}}, {"pdu1": {}, "web1": {"rack": 3}})
    main  = answer({"web": {"hosts": ["web1", "web2"]}}, {"web1": {}, "web2": {}})
    runner = Listings({"Racks": racks, "Prod web": "ansible-inventory failed: no route",
                       "Main": main})
    store = InventoryStore(tmp_path / "state", runner)
    inventory = organization.inventories["several"]
    assert store.saved("web", inventory)["state"] == NEVER

    assert store.sync(organization, "several", "Racks")
    saved = wait_for(store, organization, "several")
    assert runner.asked == ["Racks", "Racks"]
    assert [entry["state"] for entry in saved["sources"]] == [SYNCED, NEVER, NEVER]
    assert saved["state"] == NEVER and [host["name"] for host in saved["hosts"]] == ["pdu1", "web1"]

    assert store.sync(organization, "several")
    saved = wait_for(store, organization, "several")
    assert [entry["state"] for entry in saved["sources"]] == [SYNCED, FAILED, SYNCED]
    assert saved["state"] == FAILED
    assert saved["message"] == "Prod web: ansible-inventory failed: no route"
    assert [entry["host_count"] for entry in saved["sources"]] == [2, 0, 2]
    web1 = next(host for host in saved["hosts"] if host["name"] == "web1")
    assert web1["sources"] == ["Racks", "Main"] and web1["groups"] == ["racks", "web"]

    # A source that failed keeps what it listed last; another read can go on beside one.
    runner.answers["Prod web"] = main
    runner.gate.clear()
    assert store.sync(organization, "several", "Prod web")
    assert not store.sync(organization, "several", "Prod web")
    assert store.saved("web", inventory)["state"] == "syncing"
    runner.gate.set()
    saved = wait_for(store, organization, "several")
    assert saved["state"] == SYNCED and saved["message"] == ""
    assert not store.sync(organization, "several", "Nope")


def test_a_listing_kept_before_sources_still_shows(tmp_path: Path) -> None:
    config, _ = load(tmp_path)
    organization = config.organizations["web"]
    kept = tmp_path / "state/orgs/web/inventories/main.json"
    kept.parent.mkdir(parents=True)
    kept.write_text(json.dumps({"state": SYNCED, "at": "2026-12-01T00:00:00Z", "message": "",
                                "hosts": [{"name": "web1", "groups": [], "vars": {}}],
                                "groups": {}}))
    saved = InventoryStore(tmp_path / "state", Listings({})).saved(
        "web", organization.inventories["main"])
    assert (saved["state"], saved["at"]) == (SYNCED, "2026-12-01T00:00:00Z")
    assert saved["sources"][0]["state"] == SYNCED and saved["sources"][0]["host_count"] == 1
    assert [host["name"] for host in saved["hosts"]] == ["web1"]


def test_a_store_ignores_sources_no_longer_named(tmp_path: Path) -> None:
    organization, _ = several(tmp_path)
    store = InventoryStore(tmp_path / "state", Listings({"Racks": answer({}, {})}))
    kept = tmp_path / "state/orgs/web/inventories/several.json"
    kept.parent.mkdir(parents=True)
    kept.write_text(json.dumps({"sources": {"Gone": {"state": FAILED, "message": "x"}}}))
    assert store.saved("web", organization.inventories["several"])["state"] == NEVER
    store.sync(organization, "several", "Racks")
    wait_for(store, organization, "several")
    assert set(json.loads(kept.read_text())["sources"]) == {"Racks"}


