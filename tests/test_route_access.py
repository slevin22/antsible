"""Every read route, walked against a running server as three people: signed out, signed in but
outside the organization, and a member who may view it. Each must be refused or answered
exactly as the route table in server.py says. A route added without a level fails here."""

# =============================================================================
# Imports
# =============================================================================

import threading

from collections.abc import Iterator
from pathlib         import Path

import pytest

from ansible_log_viewer.artifacts       import ArtifactStore
from ansible_log_viewer.auth            import local as local_module
from ansible_log_viewer.auth.identity   import Identity
from ansible_log_viewer.auth.service    import AuthService
from ansible_log_viewer.environments    import Environments
from ansible_log_viewer.library         import Library
from ansible_log_viewer.projects        import ProjectFiles
from ansible_log_viewer.running         import Runner
from ansible_log_viewer.server          import READS, ViewerServer
from ansible_log_viewer.runs            import RunStore
from ansible_log_viewer.vault.store     import Vault

from conftest    import org_routes
from test_auth   import request
from test_config import write


# =============================================================================
# Constants
# =============================================================================

GOOD = "tidal heron quietly sings"
ROOT = Identity("setup", "setup")
ORG  = """\
name: Web
members: [local:viewer, local:boss]
grants:
  - to: local:viewer
    can: view
    on: all
  - to: local:boss
    can: admin
    on: all
"""

# The values each route is asked with, so that it finds something to answer about.
QUERIES = {
    "/api/config/file"    : {"path": "orgs/web/org.yml"},
    "/api/config/history" : {"path": "orgs/web/org.yml"},
    "/api/config/version" : {"path": "orgs/web/org.yml", "commit": "0000000"},
    "/api/playbook"       : {"project": "site", "repository": "main", "path": "site.yml"},
    "/api/project"        : {"slug": "site"},
    "/api/project/layout" : {"slug": "site"},
    "/api/inventory"      : {"slug": "web"},
    "/api/inventory/files": {"slug": "web"},
    "/api/library/search" : {"q": ""},
    "/api/workflow-run"   : {"run": "none"},
    "/api/launch-of"      : {"run": "none"},
    "/api/webhook"        : {"project": "site", "template": "hello"},
    "/api/host"           : {"name": "nowhere"},
    "/api/environments/log": {"env": "default"},
    # A name PyPI would never be asked for: refused or not, nothing leaves the test.
    "/api/pypi"           : {"name": "!"},
}

# Routes that answer "not found" for a thing that does not exist, whoever asks: a run, a
# version of a file no history holds, or a host no inventory or run knows.
ABOUT_ONE_RUN = {"/api/workflow-run", "/api/launch-of", "/api/config/version", "/api/host"}

REFUSED = {401, 403, 404}


# =============================================================================
# Helpers
# =============================================================================

@pytest.fixture(autouse=True)
def quick_hashing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(local_module, "SCRYPT_N", 2 ** 10)


@pytest.fixture
def address(tmp_path: Path) -> Iterator[str]:
    site = tmp_path / "site"
    write(site, "site.yml", "- hosts: all\n  tasks: []\n")
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", ORG)
    write(root, "orgs/web/projects/site/project.yml",
          f"name: Site\nrepository: {{ path: {site} }}\n")
    write(root, "orgs/web/projects/site/templates/hello.yml", "name: Hello\nplaybook: site.yml\n"
                                                              "inventory: inventory.ini\n")
    write(root, "orgs/web/inventories/web/inventory.yml", "name: Web\n")
    write(root, "orgs/web/inventories/web/hosts/hosts.yml", "all:\n  hosts:\n    web1: {}\n")
    auth = AuthService(tmp_path / "config", loopback_only=True, state_dir=tmp_path / "state")
    auth.change_settings({"access": {"require_sign_in": True, "admins": ["local:root"],
                                     "allow": ["local:*"]},
                          "local": {"enabled": True}}, ROOT)
    for name in ("viewer", "outsider", "boss"):
        auth.accounts.save(name, name.title(), "", False)
        auth.accounts.set_password(name, GOOD, must_change=False)
    orgs   = org_routes(tmp_path, auth)
    state  = tmp_path / "state"
    files  = ProjectFiles(state)
    vault  = Vault(state, None)
    library = Library(state)
    runner = Runner(tmp_path / "runs", state, vault, files, lambda _: {}, library=library,
                    config_root=root, artifacts=ArtifactStore(state),
                    organization_of=lambda slug: orgs.watcher.config.organizations.get(slug))
    runner.environments = Environments(state, library)
    server = ViewerServer(("127.0.0.1", 0), RunStore(tmp_path / "runs"), auth, orgs, vault=vault,
                          files=files, runner=runner)
    assert orgs.watcher.config.problems == []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


def cookie(address: str, username: str) -> str:
    status, body, headers = request(f"{address}/api/login", {
        "method": "local", "username": username, "password": GOOD})
    assert status == 200, body
    return headers["Set-Cookie"].split(";")[0]


def ask(address: str, route: str, who: str | None) -> int:
    asked = {"org": "web", **QUERIES.get(route, {})}
    query = "&".join(f"{name}={value}" for name, value in asked.items())
    headers = {"Cookie": who} if who else {}
    status, _, _ = request(f"{address}{route}?{query}", **headers)
    return status


# =============================================================================
# Tests
# =============================================================================

def test_every_read_route_names_a_known_level() -> None:
    assert {access for *_, access in READS.values()} <= {"person", "view", "edit", "admin"}


def test_every_read_route_is_refused_signed_out(address: str) -> None:
    refused = {route: ask(address, route, None) for route in READS}
    assert {route: status for route, status in refused.items() if status != 401} == {}


def test_outsiders_see_only_what_is_theirs(address: str) -> None:
    outsider = cookie(address, "outsider")
    found = {route: ask(address, route, outsider) for route in READS}
    wrong = {route: status for route, status in found.items()
             if (READS[route][3] == "person") == (status in REFUSED)}
    assert wrong == {}


def test_a_viewer_sees_what_viewing_allows_and_no_more(address: str) -> None:
    viewer = cookie(address, "viewer")
    found  = {route: ask(address, route, viewer) for route in READS}
    wrong  = {}
    for route, status in found.items():
        level = READS[route][3]
        if route in ABOUT_ONE_RUN:
            expected_ok = False   # The run asked about does not exist.
        else:
            expected_ok = level in ("person", "view")
        if expected_ok == (status in REFUSED):
            wrong[route] = status
    assert wrong == {}


def test_an_organization_administrator_sees_every_route(address: str) -> None:
    boss  = cookie(address, "boss")
    found = {route: ask(address, route, boss) for route in READS}
    wrong = {route: status for route, status in found.items()
             if (route not in ABOUT_ONE_RUN) == (status in REFUSED)}
    assert wrong == {}


# Reads outside the table, which need more than one route's answer: who may have each.
OTHER_READS = {
    "/api/session" : "anyone",
    "/api/runs"    : "person",     # Each person sees only the runs they may see.
    "/api/home"    : "person",
    "/api/settings": "server-admin",
    "/api/accounts": "server-admin",
}


def test_reads_outside_the_table_are_refused_or_answered_as_listed(address: str) -> None:
    people = {"signed out": None, "outsider": cookie(address, "outsider"),
              "viewer": cookie(address, "viewer"), "boss": cookie(address, "boss")}
    wrong = {}
    for route, level in OTHER_READS.items():
        for name, who in people.items():
            status  = ask(address, route, who)
            allowed = level == "anyone" or (level == "person" and who is not None)
            if allowed != (status == 200) or (status != 200 and status not in REFUSED):
                wrong[f"{route} as {name}"] = status
    assert wrong == {}
