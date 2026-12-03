"""The library: collections listed in library.yml, ticked by projects, given to runs."""

# =============================================================================
# Imports
# =============================================================================

import json
import time

from http    import HTTPStatus
from pathlib import Path
from typing  import Any

import pytest

from ansible_log_viewer.activity       import ActivityLog
from ansible_log_viewer.auth.identity  import Identity
from ansible_log_viewer.config.loader  import load_config
from ansible_log_viewer.config.watcher import ConfigWatcher
from ansible_log_viewer                import library as library_module
from ansible_log_viewer.library        import INSTALLED, NEVER, InstallRules, Library, _result_view
from ansible_log_viewer.library_routes import LibraryRoutes
from ansible_log_viewer.org_routes     import OrgRoutes

from test_config     import write
from test_org_routes import FakeAuth


# =============================================================================
# Constants
# =============================================================================

ORG = """\
name: Web
members: [pam:sam, pam:pat]
grants:
  - to: pam:sam
    can: edit
    on: all
  - to: pam:pat
    can: view
    on: all
"""

LIBRARY = """\
collections:
  community.general: { version: 9.1.0 }
  ansible.posix: { version: "1.5.4" }
"""

PROJECT = "name: Site\nrepository: { path: /srv }\ncollections: [community.general]\n"


# =============================================================================
# Helpers
# =============================================================================

def _config(tmp_path: Path, project: str = PROJECT) -> Path:
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", ORG)
    write(root, "orgs/web/library.yml", LIBRARY)
    write(root, "orgs/web/projects/site/project.yml", project)
    return root


def _installed(state: Path, name: str, version: str) -> None:
    namespace, collection = name.split(".")
    folder = state / "orgs" / "web" / "library" / name / version
    (folder / "collections" / "ansible_collections" / namespace / collection).mkdir(parents=True)
    (folder / "status.json").write_text(json.dumps({"state": INSTALLED, "at": "", "message": ""}))


# =============================================================================
# Tests
# =============================================================================

def test_the_library_and_project_collections_load(tmp_path: Path) -> None:
    config = load_config(_config(tmp_path))
    organization = config.organizations["web"]
    assert organization.library == {"community.general": "9.1.0", "ansible.posix": "1.5.4"}
    assert organization.projects["site"].collections == ("community.general",)


def test_a_project_may_only_tick_library_collections(tmp_path: Path) -> None:
    project = "name: Site\nrepository: { path: /srv }\ncollections: [amazon.aws]\n"
    config = load_config(_config(tmp_path, project))
    assert "web" not in config.organizations
    assert any("amazon.aws" in problem.message for file in config.files
               for problem in file.problems)


def test_a_run_sees_only_its_projects_collections(tmp_path: Path) -> None:
    state = tmp_path / "state"
    _installed(state, "community.general", "9.1.0")
    _installed(state, "ansible.posix", "1.5.4")
    library = Library(state)
    made = library.collections_path("web", {"community.general": "9.1.0"}, tmp_path / "run")
    found = sorted(path.name for path in (made / "ansible_collections").glob("*/*"))
    assert found == ["general"]
    assert (made / "ansible_collections" / "community" / "general").is_symlink()


def test_install_status_reads_back(tmp_path: Path) -> None:
    library = Library(tmp_path)
    assert library.status("web", "ansible.posix", "1.5.4").state == NEVER
    _installed(tmp_path, "ansible.posix", "1.5.4")
    assert library.status("web", "ansible.posix", "1.5.4").state == INSTALLED


def test_galaxy_results_are_trimmed_to_what_the_page_shows() -> None:
    item = {"collection_version": {"namespace": "community", "name": "general", "version": "9.1.0",
                                   "description": "x" * 900, "tags": [{"name": "tools"}],
                                   "dependencies": {"ansible.posix": ">=1"}},
            "is_deprecated": False, "is_signed": True}
    view = _result_view(item)
    assert view is not None
    assert view["name"] == "community.general"
    assert len(view["description"]) == 400
    assert view["dependencies"] == ["ansible.posix"]
    assert _result_view({"other": 1}) is None


def test_routes_list_and_guard_installs(tmp_path: Path) -> None:
    auth: Any = FakeAuth()
    orgs   = OrgRoutes(ConfigWatcher(_config(tmp_path)), ActivityLog(tmp_path / "state"), auth)
    routes = LibraryRoutes(orgs, Library(tmp_path / "state"))
    reply  = routes.library_of(Identity("pam", "pat"), "web")
    assert reply.status == HTTPStatus.OK
    by_name = {item["name"]: item for item in reply.body["collections"]}
    assert by_name["community.general"]["projects"] == [{"slug": "site", "name": "Site"}]
    assert by_name["ansible.posix"]["status"]["state"] == NEVER
    assert not reply.body["can_edit"]
    refused = routes.install(Identity("pam", "pat"), 0, {"org": "web", "name": "ansible.posix"})
    assert refused.status == HTTPStatus.NOT_FOUND
    missing = routes.install(Identity("pam", "sam"), 0, {"org": "web", "name": "amazon.aws"})
    assert missing.status == HTTPStatus.NOT_FOUND
    assert routes.library_of(Identity("pam", "stranger"), "web").status == HTTPStatus.NOT_FOUND


# -- signatures and pinned versions ------------------------------------------

def _fake_galaxy(monkeypatch: pytest.MonkeyPatch, calls: list[list[str]],
                 installs: dict[str, str]) -> None:
    """ansible-galaxy that records its command and puts collections with MANIFEST.json files
    in place."""
    import json as json_module
    import subprocess as subprocess_module

    def run(command: list[str], *_: object,
            **__: object) -> subprocess_module.CompletedProcess[str]:
        calls.append(command)
        target = Path(command[command.index("-p") + 1]) / "ansible_collections"
        for full, version in installs.items():
            namespace, name = full.split(".")
            folder = target / namespace / name
            folder.mkdir(parents=True)
            (folder / "MANIFEST.json").write_text(json_module.dumps({"collection_info": {
                "namespace": namespace, "name": name, "version": version}}))
        return subprocess_module.CompletedProcess(command, 0, "installed", "")
    monkeypatch.setattr(library_module, "run_bounded", run)


def _wait(library: Library, name: str, version: str) -> Any:
    for _ in range(100):
        status = library.status("web", name, version)
        if status.state not in ("installing", "not installed"):
            return status
        time.sleep(0.05)
    raise AssertionError("the install never ended")


def test_an_install_records_its_exact_set_and_a_reinstall_keeps_it(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []
    _fake_galaxy(monkeypatch, calls, {"community.general": "9.5.0", "ansible.utils": "4.1.0"})
    library = Library(tmp_path)
    monkeypatch.setattr(library, "signed", lambda *_: False)
    library.install("web", "community.general", "9.5.0")
    status = _wait(library, "community.general", "9.5.0")
    assert status.state == "installed" and status.signed is False and not status.verified
    assert status.contents == {"community.general": "9.5.0", "ansible.utils": "4.1.0"}
    assert "community.general:==9.5.0" in calls[0]
    library.install("web", "community.general", "9.5.0")
    time.sleep(0.2)
    _wait(library, "community.general", "9.5.0")
    assert "--no-deps" in calls[1] and "-r" in calls[1]


def test_a_library_of_signed_only_refuses_unsigned_and_checks_with_the_keyring(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []
    _fake_galaxy(monkeypatch, calls, {"community.general": "9.5.0"})
    library = Library(tmp_path)
    rules = InstallRules(signed_only=True, keyring="/etc/antsible/galaxy.kbx")
    monkeypatch.setattr(library, "signed", lambda *_: False)
    library.install("web", "community.general", "9.5.0", rules)
    refused = _wait(library, "community.general", "9.5.0")
    assert refused.state == "failed" and "no signature" in refused.message and calls == []
    monkeypatch.setattr(library, "signed", lambda *_: True)
    library.install("web", "community.general", "9.5.0", rules)
    time.sleep(0.2)
    checked = _wait(library, "community.general", "9.5.0")
    assert checked.state == "installed" and checked.verified
    assert calls[0][calls[0].index("--keyring") + 1] == "/etc/antsible/galaxy.kbx"
    assert "+1" in calls[0]
