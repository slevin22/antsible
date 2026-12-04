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

from antsible.config.loader   import load_config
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
                       source: str = "", report: dict[str, Any] | None = None,
                       **_options: Any) -> dict[str, Any] | str:
        # A read asks once with its report (what Ansible reads); the listings of its saved
        # copy, and of the sources together, follow without one.
        if report is not None:
            report.update(paths=[f"/srv/{source}"], said=["[WARNING]: a warning"])
            self.gate.wait(5)
            self.asked.append(source)
        if not source:
            return "Not listed together by this stand-in."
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
    ("sources:\n  - { name: A }\n", "Give one of files, project, inventory or rules."),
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
    # The filtered source stands as one folder for each path of what it filters (everything
    # is two inventories), each beside that path's group_vars/ and host_vars/.
    assert len(every) == 4 and all(path.startswith(str(private)) for path in every[1:3])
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
    assert "ansible_group_priority" not in web1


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
    # Ansible reads the source once; its saved copy is listed from there.
    assert runner.asked == ["Racks"]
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




# =============================================================================
# Tests: reads as runs
# =============================================================================

def test_each_read_is_kept_as_a_run(tmp_path: Path) -> None:
    from antsible.routes.orgs import run_place
    from antsible.runs        import RunStore
    organization, root = several(tmp_path)
    runner = Listings({"Racks": answer({"racks": {"hosts": ["pdu1"]}}, {"pdu1": {}}),
                       "Main": "ansible-inventory failed: no hosts", "Prod web": {}})
    runner.run_dir = tmp_path / "runs"  # type: ignore[attr-defined]
    store = InventoryStore(tmp_path / "state", runner)
    store.sync(organization, "several", "Racks", by="local:sam")
    wait_for(store, organization, "several")
    store.sync(organization, "several", "Main")
    saved = wait_for(store, organization, "several")
    runs = {run["read_source"]: run for run in RunStore(tmp_path / "runs").list_runs()}
    assert set(runs) == {"Racks", "Main"}
    assert runs["Racks"]["playbook"] == "Read Several: Racks"
    assert (runs["Racks"]["outcome"], runs["Main"]["outcome"]) == ("finished", "failed")
    assert runs["Racks"]["read_inventory"] == "several" and runs["Racks"]["read_by"] == "local:sam"
    assert saved["sources"][0]["run"] == runs["Racks"]["id"]
    events = (tmp_path / "runs" / runs["Main"]["id"] / "events.jsonl").read_text()
    assert "Could not be read: ansible-inventory failed: no hosts" in events
    assert "Read /srv/Main with ansible-inventory --list." in events
    assert "[WARNING]: a warning" in events
    config = load_config(root)
    _, thing = run_place(config, "web", None, "several")
    assert (thing.kind, thing.name) == ("inventory", "Several")


class LiveListings(Listings):
    """Stands in for a runner that reads live: Ansible's lines go to the run as they come."""

    def list_inventory(self, _organization: Any, _slug: str, export: bool,
                       source: str = "", report: dict[str, Any] | None = None,
                       **_options: Any) -> dict[str, Any] | str:
        live = (report or {}).get("live")
        if callable(live) and report is not None:
            live(f"Read /srv/{source} with ansible-inventory --list.")
            live("[WARNING]: said while reading")
            report.update(paths=[f"/srv/{source}"], said=["[WARNING]: said while reading"],
                          streamed=True)
            self.gate.wait(5)
        self.asked.append(source)
        if not source:
            return "Not listed together by this stand-in."
        return self.answers[source]


def test_a_read_is_written_as_it_happens_and_its_run_is_known_meanwhile(tmp_path: Path) -> None:
    from antsible.runs import RunStore
    organization, _ = several(tmp_path)
    runner = LiveListings({"Racks": answer({"racks": {"hosts": ["pdu1"]}}, {"pdu1": {}})})
    runner.run_dir = tmp_path / "runs"  # type: ignore[attr-defined]
    runner.gate.clear()
    store = InventoryStore(tmp_path / "state", runner)
    store.sync(organization, "several", "Racks")
    for _ in range(200):
        reading = store.saved("web", organization.inventories["several"])["sources"][0]
        if reading.get("run"):
            break
        threading.Event().wait(0.02)
    assert reading["state"] == "syncing" and reading["run"]
    events = tmp_path / "runs" / reading["run"] / "events.jsonl"
    for _ in range(200):
        if "said while reading" in events.read_text():
            break
        threading.Event().wait(0.02)
    assert "said while reading" in events.read_text()
    runner.gate.set()
    saved = wait_for(store, organization, "several")
    assert saved["sources"][0]["run"] == reading["run"]
    text = events.read_text()
    assert text.count("said while reading") == 1 and text.count("Read /srv/Racks") == 1
    assert [run["outcome"] for run in RunStore(tmp_path / "runs").list_runs()] == ["finished"]


class UnparsedListings(Listings):
    """Stands in for Ansible giving up on a source: no hosts, a warning, and success."""

    def list_inventory(self, _organization: Any, _slug: str, export: bool,
                       source: str = "", report: dict[str, Any] | None = None,
                       **_options: Any) -> dict[str, Any] | str:
        if report is not None:
            report.update(paths=[f"/srv/{source}"], unparsed=[f"/srv/{source}"],
                          unparsed_reason="This module requires Python Requests.")
        return answer({}, {})


def test_a_source_ansible_cannot_parse_is_a_failed_read(tmp_path: Path) -> None:
    organization, _ = several(tmp_path)
    store = InventoryStore(tmp_path / "state", UnparsedListings({}))
    store.sync(organization, "several", "Racks")
    saved = wait_for(store, organization, "several")
    racks = saved["sources"][0]
    assert racks["state"] == "failed"
    assert racks["message"] == ("Ansible could not read /srv/Racks as an inventory: "
                                "This module requires Python Requests.")


def test_runs_use_the_saved_copy_and_read_again_only_when_due(tmp_path: Path) -> None:
    from dataclasses import replace
    from antsible.inventories import InventoryFailed, InventoryPaths
    from antsible.projects    import ProjectFiles
    organization, root = several(tmp_path)
    runner = Listings({"Racks": answer({"racks": {"hosts": ["pdu1"]}},
                                       {"pdu1": {"label": {"__ansible_unsafe": "{{ bad }}"}}}),
                       "Hosts": answer({"web": {"hosts": ["web1"]}}, {"web1": {}})})
    store = InventoryStore(tmp_path / "state", runner)
    # Never read: read first, each source of it and of what it is made from.
    store.ready_for_use(organization, ["several"])
    first = list(runner.asked)
    assert "Racks" in first and "Hosts" in first
    # Read, with no cache timeout: used as it is.
    store.ready_for_use(organization, ["several"])
    assert runner.asked == first
    # A run reads the saved copy, Ansible's unsafe marking kept.
    paths = InventoryPaths(root, ProjectFiles(tmp_path / "state"))
    paths.saved_file = store.saved_file
    private = tmp_path / "private"
    private.mkdir()
    shown = paths.paths(organization, ["main"], private, {}, use_saved=True)
    assert shown == [str(private / "saved-main-0")]
    assert "web1" in (Path(shown[0]) / "hosts.yml").read_text()
    racks = paths._saved(organization, organization.inventories["several"], 0,
                         organization.inventories["several"].sources[0], private)
    assert racks is not None and "!unsafe '{{ bad }}'" in (Path(racks) / "hosts.yml").read_text()
    # A cache timeout of 0 reads before every run; a read that fails stops it.
    timed = replace(organization, inventories={**organization.inventories, "several": replace(
        organization.inventories["several"], cache_minutes=0)})
    store.ready_for_use(timed, ["several"])
    assert runner.asked.count("Racks") == 2 * first.count("Racks")
    runner.answers["Racks"] = "ansible-inventory failed: the API is down"
    with pytest.raises(InventoryFailed, match="the API is down"):
        store.ready_for_use(timed, ["several"])


def test_a_write_that_fails_ends_that_read_and_the_others_still_go(tmp_path: Path) -> None:
    from antsible.runs import RunStore
    organization, _ = several(tmp_path)
    main = answer({"web": {"hosts": ["web1"]}}, {"web1": {}})
    runner = Listings({"Racks": answer({"racks": {"hosts": ["pdu1"]}}, {"pdu1": {}}),
                       "Prod web": main, "Main": main})
    runner.run_dir = tmp_path / "runs"  # type: ignore[attr-defined]
    store = InventoryStore(tmp_path / "state", runner)

    def full(*_args: Any) -> None:
        raise OSError("No space left on device")
    store._keep_saved = full  # type: ignore[method-assign]
    store.sync(organization, "several")
    saved = wait_for(store, organization, "several")
    assert [entry["state"] for entry in saved["sources"]] == [FAILED, SYNCED, SYNCED]
    assert "OSError" in saved["sources"][0]["message"]
    outcomes = {run["read_source"]: run["outcome"]
                for run in RunStore(tmp_path / "runs").list_runs()}
    assert outcomes == {"Racks": "failed", "Prod web": "finished", "Main": "finished"}


def test_a_source_changed_since_its_read_is_read_again(tmp_path: Path) -> None:
    from dataclasses import replace
    organization, _ = several(tmp_path)
    runner = Listings({"Racks": answer({"racks": {"hosts": ["pdu1"]}}, {"pdu1": {}}),
                       "Hosts": answer({}, {})})
    store = InventoryStore(tmp_path / "state", runner)
    inventory = organization.inventories["several"]
    store.ready_for_use(organization, ["several"])
    racks = inventory.sources[0]
    assert not store._due("web", inventory, racks)
    moved = replace(racks, files="elsewhere")
    assert store.saved_file("web", "several", moved) != store.saved_file("web", "several", racks)
    assert store._due("web", inventory, moved)


def test_a_read_keeps_a_source_added_while_it_went_on(tmp_path: Path) -> None:
    from dataclasses import replace
    organization, _ = several(tmp_path)
    runner = Listings({"Racks": answer({"racks": {"hosts": ["pdu1"]}}, {"pdu1": {}}),
                       "Main": answer({"web": {"hosts": ["web1"]}}, {"web1": {}})})
    store = InventoryStore(tmp_path / "state", runner)
    inventory = organization.inventories["several"]
    # The read of Racks starts with a config that has no Main yet...
    before = replace(organization, inventories={**organization.inventories, "several": replace(
        inventory, sources=(inventory.sources[0],))})
    runner.gate.clear()
    store.sync(before, "several", "Racks")
    # ...which is added and read meanwhile.
    threading.Thread(target=lambda: (threading.Event().wait(0.1), runner.gate.set())).start()
    store._sync(organization, "several", ["Main"], "")
    saved = wait_for(store, organization, "several")
    assert {entry["name"]: entry["state"] for entry in saved["sources"]} == {
        "Racks": SYNCED, "Prod web": NEVER, "Main": SYNCED}


def test_an_inventory_with_no_sources_gives_a_run_nothing(tmp_path: Path) -> None:
    from dataclasses import replace
    organization, root = several(tmp_path)
    empty = replace(organization, inventories={**organization.inventories, "several": replace(
        organization.inventories["several"], sources=())})
    paths = InventoryPaths(root, ProjectFiles(tmp_path / "state"))
    with pytest.raises(InventoryFailed, match="no sources"):
        paths.paths(empty, ["several"], tmp_path, {})


def test_a_damaged_state_file_still_shows(tmp_path: Path) -> None:
    organization, _ = several(tmp_path)
    kept = tmp_path / "state/orgs/web/inventories/several.json"
    kept.parent.mkdir(parents=True)
    kept.write_text(json.dumps({"sources": ["not", "a", "mapping"]}))
    store = InventoryStore(tmp_path / "state", Listings({}))
    assert store.saved("web", organization.inventories["several"])["state"] == NEVER


def test_runs_filter_their_inventories_in_their_own_container(tmp_path: Path,
                                                              monkeypatch: Any) -> None:
    import antsible.running.preparation as preparation
    from antsible.running.containers import Sandbox
    boxes: list[Any] = []
    monkeypatch.setattr(preparation, "asker", lambda sandbox, *_args: boxes.append(sandbox)
                        or (lambda *_: (_ for _ in ()).throw(AssertionError("asked"))))
    prep = preparation.Preparation.__new__(preparation.Preparation)
    box = Sandbox("image")
    prep.sandbox = lambda *_args: box  # type: ignore[method-assign]
    prep.ready_for_use = None
    prep.organization_of = lambda _slug: object()
    prep.inventory_paths = type("Paths", (), {"paths": lambda *_args, **options: [
        options["ask"]]})()
    launch = type("Launch", (), {"organization": "web", "template": type(
        "Template", (), {"inventories": ("several",), "name": "Deploy"})()})()
    asked = prep.inventories(launch, tmp_path, {})  # type: ignore[arg-type]
    assert boxes == [box] and asked is not None and callable(asked[0])


# =============================================================================
# Tests: a source's file
# =============================================================================

class Orgs:
    """Stands in for OrgRoutes: one organization, everyone may do everything but ``denied``."""

    def __init__(self, organization: Organization, root: Path, denied: set[str]) -> None:
        self.organization = organization
        self.denied   = denied
        self.watcher  = type("Watcher", (), {"root": root})()
        self.activity = type("Activity", (), {"record": lambda *_args, **_kw: None})()

    def member_of(self, _person: Any, slug: str) -> Organization | None:
        return self.organization if slug == self.organization.slug else None

    def allows(self, _organization: Any, _person: Any, action: str, _thing: Any) -> bool:
        return action not in self.denied

    def is_admin(self, _person: Any) -> bool:
        return False


def project_source(tmp_path: Path, repository: str) -> tuple[Any, Path]:
    from antsible.routes.inventories import InventoryRoutes
    folder = tmp_path / "site"
    folder.mkdir()
    (folder / "inv.yml").write_text("all:\n  children:\n    web:\n      hosts:\n        web1: {}\n")
    config, root = load(tmp_path, {
        "orgs/web/projects/site/project.yml": f"name: Site\nrepository: {repository}\n",
        "orgs/web/inventories/cloud/inventory.yml":
            "name: Cloud\nsources:\n  - { name: CMDB, project: site, path: inv.yml }\n"
            "  - { name: Own, files: cloud/aws_ec2.yml }\n  - { name: Racks, files: racks }\n"})
    assert config.problems == []
    orgs = Orgs(config.organizations["web"], root, set())
    return InventoryRoutes(orgs, None, ProjectFiles(tmp_path / "state")), folder  # type: ignore[arg-type]


def test_a_project_folders_source_file_is_read_checked_and_saved(tmp_path: Path) -> None:
    routes, folder = project_source(tmp_path, f"{{ path: {tmp_path / 'site'} }}")
    shown = routes.source_file(None, "web", "cloud", "CMDB").body
    assert shown["writable"] and shown["text"].startswith("all:")
    ask = {"org": "web", "inventory": "cloud", "source": "CMDB"}
    bad = routes.check_source_file(None, None, {**ask, "text": "web: [unclosed\n"}).body
    assert "not valid YAML" in bad["problems"][0]["message"]
    saved = routes.save_source_file(None, None, {**ask, "text": "all: {}\n", "base": shown["base"]})
    assert saved.body == {"saved": True} and (folder / "inv.yml").read_text() == "all: {}\n"
    stale = routes.save_source_file(None, None, {**ask, "text": "all:\n", "base": shown["base"]})
    assert stale.status == 409 and "changed since" in stale.body["error"]


def test_only_an_inventory_file_is_changed_and_never_left_runnable(tmp_path: Path) -> None:
    import hashlib
    from dataclasses import replace
    routes, folder = project_source(tmp_path, f"{{ path: {tmp_path / 'site'} }}")
    (folder / "inv.yml").chmod(0o755)
    ask = {"org": "web", "inventory": "cloud", "source": "CMDB"}
    shown = routes.source_file(None, "web", "cloud", "CMDB").body
    routes.save_source_file(None, None, {**ask, "text": "all: {}\n", "base": shown["base"]})
    assert (folder / "inv.yml").stat().st_mode & 0o111 == 0
    # A source that names a playbook (or a script) is never written here.
    (folder / "deploy.yml").write_text("- hosts: all\n  tasks: []\n")
    organization = routes.orgs.organization
    cloud = organization.inventories["cloud"]
    moved = replace(cloud, sources=(replace(cloud.sources[0], path="deploy.yml"),
                                    *cloud.sources[1:]))
    routes.orgs.organization = replace(organization,
                                       inventories={**organization.inventories, "cloud": moved})
    shown = routes.source_file(None, "web", "cloud", "CMDB").body
    assert not shown["writable"] and "does not look like an inventory" in shown["why"]
    base = hashlib.sha256((folder / "deploy.yml").read_text().encode()).hexdigest()
    refused = routes.save_source_file(None, None, {**ask, "text": "x\n", "base": base})
    assert refused.status == 409 and (folder / "deploy.yml").read_text().startswith("- hosts")


def test_a_git_projects_file_is_changed_in_its_repository(tmp_path: Path) -> None:
    routes, _ = project_source(tmp_path, "{ git: https://example.test/site.git }")
    shown = routes.source_file(None, "web", "cloud", "CMDB").body
    assert not shown["writable"] and "https://example.test/site.git" in shown["why"]
    refused = routes.save_source_file(None, None, {"org": "web", "inventory": "cloud",
                                                   "source": "CMDB", "text": "", "base": ""})
    assert refused.status == 409


def test_own_sources_open_in_the_config_or_hosts_editor(tmp_path: Path) -> None:
    routes, _ = project_source(tmp_path, f"{{ path: {tmp_path / 'site'} }}")
    assert routes.source_file(None, "web", "cloud", "Own").body == {
        "where": "config", "path": "orgs/web/inventories/cloud/cloud/aws_ec2.yml"}
    assert routes.source_file(None, "web", "cloud", "Racks").body == {
        "where": "folder", "folder": "orgs/web/inventories/cloud/racks"}


def test_a_project_file_needs_the_right_to_change_the_project(tmp_path: Path) -> None:
    routes, _ = project_source(tmp_path, f"{{ path: {tmp_path / 'site'} }}")
    routes.orgs.denied = {"config.edit"}
    assert routes.source_file(None, "web", "cloud", "CMDB").status == 403


def test_a_projects_inventory_looking_files_are_offered(tmp_path: Path) -> None:
    from antsible.projects import _inventories_in
    files = {"hosts.ini": "[web]\nweb1\n", "site.yml": "- hosts: all\n", "hosts": "web1\n",
             "inventory/prod.yml": "web: {}\n", "inventory/group_vars/web.yml": "x: 1\n",
             "cloud/aws_ec2.yml": "plugin: amazon.aws.aws_ec2\n", "roles/x/hosts.ini": "a\n",
             "docs/notes.yml": "title: x\n", "inventories/staging": "web2\n"}
    for path, text in files.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text)
    assert sorted(_inventories_in(tmp_path, 100)) == [
        "cloud/aws_ec2.yml", "hosts", "hosts.ini", "inventories/staging", "inventory/prod.yml"]


def test_a_read_run_hides_the_secrets_it_is_told_of(tmp_path: Path) -> None:
    from antsible.inventory_runs import ReadRun
    run = ReadRun(tmp_path, "org", "Main", "main", "cloud")
    run.learn(["s3cr3t-{{token}}"])
    run.note("plugin warned about s3cr3t-{{token}}")
    run.end(failed=False)
    assert "s3cr3t" not in (tmp_path / run.run_id / "events.jsonl").read_text()


def test_a_selection_check_never_reads_an_inventory(tmp_path: Path) -> None:
    import antsible.running.preparation as preparation
    prep = preparation.Preparation.__new__(preparation.Preparation)
    reads: list[Any] = []
    prep.ready_for_use = lambda *args: reads.append(args)
    prep.organization_of = lambda _slug: object()
    asked: list[dict[str, Any]] = []
    prep.inventory_paths = type("Paths", (), {"paths": lambda *_args, **options: (
        asked.append(options), [])[1]})()
    launch = type("Launch", (), {"organization": "web", "template": type(
        "Template", (), {"inventories": ("several",), "name": "Deploy"})()})()
    with pytest.raises(InventoryFailed, match="not been read yet"):
        prep.inventories(launch, tmp_path, {}, ask=lambda *_: None,  # type: ignore[arg-type]
                         reading=False)
    assert reads == [] and asked[0]["saved_only"] and asked[0]["use_saved"]


@pytest.mark.parametrize("path", ["inventory.yml", "inventory.yml/", "inventory.yml//"])
def test_a_source_may_not_be_the_inventorys_own_file_however_it_is_written(path: str) -> None:
    from antsible.config.kinds import OWN_PATH
    assert OWN_PATH.check(path, ("files",))
    assert not OWN_PATH.check("hosts/", ("files",))
    assert not OWN_PATH.check("static/hosts", ("files",))


def test_a_file_without_an_extension_is_a_config_file_not_a_folder(tmp_path: Path) -> None:
    routes, folder = project_source(tmp_path, f"{{ path: {tmp_path / 'site'} }}")
    del folder
    root = routes.orgs.watcher.root
    (root / "orgs/web/inventories/cloud/static").mkdir()
    (root / "orgs/web/inventories/cloud/static/hosts").write_text("[web]\nweb1\n")
    organization = routes.orgs.organization
    from dataclasses import replace
    cloud = organization.inventories["cloud"]
    moved = replace(cloud, sources=(InventorySource(name="Static", kind="files",
                                                    files="static/hosts"),))
    routes.orgs.organization = replace(organization,
                                       inventories={**organization.inventories, "cloud": moved})
    shown = routes.source_file(None, "web", "cloud", "Static").body
    assert shown["where"] == "config" and shown["path"].endswith("static/hosts")


def test_an_inventory_is_merged_once_until_its_file_changes(tmp_path: Path,
                                                           monkeypatch: Any) -> None:
    import antsible.inventory_store as store_module
    organization, _ = several(tmp_path)
    runner = Listings({"Racks": answer({"racks": {"hosts": ["pdu1"]}}, {"pdu1": {}}),
                       "Main": answer({}, {}), "Prod web": answer({}, {})})
    store = InventoryStore(tmp_path / "state", runner)
    inventory = organization.inventories["several"]
    calls: list[int] = []
    real = store_module.merged
    monkeypatch.setattr(store_module, "merged",
                        lambda *args, **kw: (calls.append(1), real(*args, **kw))[1])
    store.sync(organization, "several", "Racks")
    first = wait_for(store, organization, "several")
    count = len(calls)
    assert count and store.saved("web", inventory) == first and len(calls) == count
    store.sync(organization, "several", "Main")
    wait_for(store, organization, "several")
    store.saved("web", inventory)
    assert len(calls) > count
