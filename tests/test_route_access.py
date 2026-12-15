"""Every route, walked against a running server as people at each level: signed out, signed in
but outside the organization, and members who may view, run, edit, and administer it. Each must
be refused or answered exactly as the route tables in server.py say. A route added without a
level fails here."""

# =============================================================================
# Imports
# =============================================================================

import json
import socket
import threading
import time

from collections.abc import Iterator
from pathlib         import Path
from typing          import Any

import pytest

from antsible.artifacts      import ArtifactStore
from antsible.auth           import local as local_module
from antsible.auth.identity  import Identity
from antsible.auth.service   import AuthService
from antsible.config.history import ConfigHistory
from antsible.environments   import Environments
from antsible.library        import Library
from antsible.projects       import ProjectFiles
from antsible.running        import Runner
from antsible.server         import CHANGES, READS, AntsibleServer
from antsible.runs           import RunStore
from antsible.vault.store    import Vault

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
members: [local:viewer, local:runner, local:editor, local:boss]
grants:
  - to: local:viewer
    can: view
    on: all
  - to: local:runner
    can: run
    on: all
  - to: local:editor
    can: edit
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
    "/api/playbook/tags"  : {"project": "site", "repository": "main", "path": "site.yml"},
    "/api/playbook/role-file": {"project": "site", "repository": "main", "path": "site.yml",
                                "file": "roles/web/tasks/main.yml"},
    "/api/project"        : {"slug": "site"},
    "/api/project/layout" : {"slug": "site"},
    "/api/inventory"      : {"slug": "web"},
    "/api/inventory/files": {"slug": "web"},
    "/api/inventory/source-file": {"slug": "web", "source": "Hosts"},
    "/api/inventory/groups": {"slug": "web"},
    "/api/library/search" : {"q": ""},
    "/api/examples"       : {"kind": "template"},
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

PEOPLE = ("outsider", "viewer", "runner", "editor", "boss")
# What each person may do here: the outsider only what is anyone's own; the others their level.
RANK   = {"outsider": 0, "viewer": 1, "runner": 2, "editor": 3, "boss": 4}
NEEDS  = {"person": 0, "view": 1, "run": 2, "edit": 3, "admin": 4,
          # No one here: the server's administrators, and whoever a workflow step names.
          "server": 9, "approver": 9}

TEMPLATES = "orgs/web/projects/site/templates"
HELLO     = "name: Hello\nplaybook: site.yml\ninventory: inventory.ini\n"


def body_for(route: str, person: str) -> dict[str, Any] | None:
    """A request each route can act on, so a refusal can only mean access; None for routes
    about one run, approval or token, which none of these people have made (they are checked
    to refuse those below their level, and answer "not found" to everyone else)."""
    mine = f"{TEMPLATES}/t-{person}.yml"
    bodies: dict[str, dict[str, Any]] = {
        "/api/credentials/set"    : {"name": "deploy",
                                     "values": {"secret": "Zq8-unguessable-Wx"}},
        "/api/credentials/remove" : {"name": "deploy"},
        "/api/projects/sync"      : {"project": "site"},
        "/api/launch"             : {"project": "site", "template": "hello"},
        "/api/launch/preview"     : {"project": "site", "template": "hello"},
        "/api/launch/check-vars"  : {"project": "site", "template": "hello", "text": "a: 1"},
        "/api/fill/preview"       : {"project": "site", "template": "hello", "text": "{{ 1 }}"},
        "/api/queue/next"         : {"run": "none"},
        "/api/workflow/launch"    : {"project": "site", "workflow": "flow"},
        "/api/config/check"       : {"path": f"{TEMPLATES}/hello.yml", "text": HELLO},
        "/api/config/save"        : {"path": f"{TEMPLATES}/hello.yml", "text": HELLO, "base": ""},
        "/api/config/move"        : {"from": mine, "to": f"{TEMPLATES}/G-{person}"},
        "/api/config/link"        : {"from": f"{TEMPLATES}/l-{person}.yml",
                                     "to": f"{TEMPLATES}/G-{person}"},
        "/api/config/group"       : {"path": f"{TEMPLATES}/N-{person}"},
        "/api/config/group/remove": {"path": f"{TEMPLATES}/R-{person}"},
        "/api/config/check-many"  : {"files": [{"path": f"{TEMPLATES}/hello.yml", "text": HELLO}]},
        "/api/config/save-many"   : {"files": [{"path": f"{TEMPLATES}/hello.yml", "text": HELLO,
                                                "base": ""}]},
        "/api/config/bulk"        : {"key": "credentials", "action": "remove", "value": "deploy",
                                     "items": [{"kind": "template", "project": "site",
                                                "slug": "hello"}]},
        "/api/preferences/panels" : {"panels": {}},
        "/api/preferences/accent" : {"accent": None},
        "/api/preferences/options": {"options": {"vim_keys": True}},
        "/api/runs/clear"         : {},
        "/api/schedules/pause"    : {"project": "site", "schedule": "nightly", "paused": True},
        "/api/schedules/preview"  : {"rule": "day at 02:00", "timezone": "UTC"},
        "/api/orgs/delete"        : {"confirm": "not its name"},
        "/api/tokens/create"      : {"name": f"t-{person}", "organization": "web",
                                     "level": "view", "days": 1},
        "/api/webhooks/secret"    : {"project": "site", "template": "hello"},
        "/api/probes/release"     : {"person": "local:viewer"},
        "/api/inventories/sync"   : {"inventory": "web"},
        "/api/environments/build" : {"env": "default"},
        "/api/environments/check" : {"env": "default"},
        "/api/environments/test"  : {"env": "default"},
    }
    return bodies.get(route)


# =============================================================================
# Helpers
# =============================================================================

@pytest.fixture(autouse=True)
def quick_hashing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(local_module, "SCRYPT_N", 2 ** 10)


@pytest.fixture
def address(tmp_path: Path) -> Iterator[str]:
    site = tmp_path / "site"
    write(site, "site.yml", "- hosts: all\n  roles: [web]\n")
    write(site, "roles/web/tasks/main.yml", "- ping:\n")
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", ORG)
    write(root, "orgs/web/projects/site/project.yml",
          f"name: Site\nrepository: {{ path: {site} }}\n")
    write(root, "orgs/web/projects/site/templates/hello.yml", "name: Hello\nplaybook: site.yml\n"
                                                              "inventory: inventory.ini\n")
    write(root, "orgs/web/projects/site/workflows/flow.yml",
          "name: Flow\nsteps:\n  one: { run: hello }\n")
    write(root, "orgs/web/projects/site/schedules/nightly.yml",
          "name: Nightly\nrun: hello\nevery: day at 02:00\npaused: true\n")
    write(root, "orgs/web/credentials.yml", "credentials:\n  deploy:\n    kind: password\n")
    # Each person changes files of their own, so one person's move never undoes another's test.
    for name in PEOPLE:
        for prefix in ("t", "l"):
            write(root, f"orgs/web/projects/site/templates/{prefix}-{name}.yml",
                  f"name: {prefix} {name}\nplaybook: site.yml\ninventory: inventory.ini\n")
        for group in ("G", "R"):
            write(root, f"orgs/web/projects/site/templates/{group}-{name}/.keep", "")
    write(root, "orgs/web/inventories/web/inventory.yml", "name: Web\n")
    write(root, "orgs/web/inventories/web/hosts/hosts.yml", "all:\n  hosts:\n    web1: {}\n")
    auth = AuthService(tmp_path / "config", state_dir=tmp_path / "state")
    auth.change_settings({"access": {"require_sign_in": True, "admins": ["local:root"],
                                     "allow": ["local:*"]},
                          "local": {"enabled": True}}, ROOT)
    for name in PEOPLE:
        auth.accounts.save(name, name.title(), "", False)
        auth.accounts.set_password(name, GOOD, must_change=False)
    orgs   = org_routes(tmp_path, auth)
    # Config history on, so the read of one version has a real version to read.
    orgs.history = ConfigHistory(root)
    orgs.history.start()
    state  = tmp_path / "state"
    files  = ProjectFiles(state)
    vault  = Vault(state, None)
    library = Library(state)
    runner = Runner(tmp_path / "runs", state, vault, files, lambda _: {}, library=library,
                    config_root=root, artifacts=ArtifactStore(state),
                    organization_of=lambda slug: orgs.watcher.config.organizations.get(slug))
    runner.environments = Environments(state, library)
    server = AntsibleServer(("127.0.0.1", 0), RunStore(tmp_path / "runs"), auth, orgs, vault=vault,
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
    "/api/settings/integrations"     : "server-admin",
    "/api/settings/template-defaults": "server-admin",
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



# =============================================================================
# Tests: changes
# =============================================================================

def about_one(route: str, person: str) -> dict[str, Any]:
    """A well-formed request about a run, approval, token or other thing no one here has."""
    return {
        "/api/survey/options"      : {"project": "site", "template": "hello", "question": "none"},
        "/api/runs/cancel"         : {"run": "none"},
        "/api/runs/again"          : {"run": "none"},
        "/api/runs/delete"         : {"runs": ["none"]},
        "/api/workflow-runs/cancel": {"run": "none"},
        "/api/workflow-runs/delete": {"run": "none"},
        "/api/tokens/revoke"       : {"id": "none"},
        "/api/approvals/decide"    : {"run": "none", "step": "none", "approve": True},
        "/api/library/install"     : {"name": "community.general"},
        "/api/artifacts/delete"    : {"project": "site", "name": "none", "version": "1"},
        "/api/artifacts/make-public": {"project": "site", "name": "none", "version": "1"},
        "/api/config/unlink"       : {"path": f"{TEMPLATES}/G-{person}/l-{person}.yml"},
    }.get(route, {})


def change(address: str, route: str, who: str | None, body: dict[str, Any] | None,
           person: str = "outsider") -> int:
    headers = {"Cookie": who} if who else {}
    sent    = body if body is not None else about_one(route, person)
    status, _, _ = request(f"{address}{route}", {"org": "web", **sent}, **headers)
    return status


def test_every_change_route_names_a_known_level() -> None:
    assert {access for *_, access in CHANGES.values()} <= set(NEEDS)


def test_every_change_route_is_refused_signed_out(address: str) -> None:
    found = {route: change(address, route, None, body_for(route, "outsider"))
             for route in CHANGES}
    assert {route: status for route, status in found.items() if status != 401} == {}


def test_each_person_changes_exactly_what_their_level_allows(address: str) -> None:
    people = {name: cookie(address, name) for name in PEOPLE}
    wrong  = {}
    for route, (*_, access) in CHANGES.items():
        for name, who in people.items():
            body    = body_for(route, name)
            allowed = RANK[name] >= NEEDS[access]
            status  = change(address, route, who, body, name)
            refused = status in REFUSED
            # Without a real run, approval or token to act on, everyone is answered "not
            # found": only refusals below the level say anything.
            if (body is not None and allowed == refused) or (not allowed and not refused):
                wrong[f"{route} as {name}"] = status
    assert wrong == {}


def test_reads_about_one_thing_answer_viewers_and_refuse_outsiders(address: str) -> None:
    """The four reads about one run, version or host, asked about real ones this time."""
    boss = cookie(address, "boss")
    status, body, _ = request(f"{address}/api/launch", {"org": "web", "project": "site",
                                                        "template": "hello"}, Cookie=boss)
    assert status == 202, body
    run = json.loads(body)["run"]
    status, body, _ = request(f"{address}/api/workflow/launch", {"org": "web", "project": "site",
                                                                 "workflow": "flow"}, Cookie=boss)
    assert status == 202, body
    workflow = json.loads(body)["run"]
    status, body, _ = request(f"{address}/api/inventories/sync", {"org": "web",
                                                                  "inventory": "web"}, Cookie=boss)
    assert status < 300, body
    history = json.loads(request(f"{address}/api/config/history?org=web&path=orgs/web/org.yml",
                                 Cookie=boss)[1])
    asked = {"/api/launch-of": f"run={run}", "/api/workflow-run": f"run={workflow}",
             "/api/host": "name=web1"}
    commit = history["versions"][0]["commit"]
    asked["/api/config/version"] = f"path=orgs/web/org.yml&commit={commit}"
    wrong = {}
    for name, ok in (("viewer", True), ("outsider", False), ("boss", True)):
        who = cookie(address, name)
        for route, query in asked.items():
            status = 0
            for _ in range(50):  # The host is known once the inventory has been read.
                status = request(f"{address}{route}?org=web&{query}", Cookie=who)[0]
                if status != 404 or not ok:
                    break
                time.sleep(0.2)
            if ok != (status == 200):
                wrong[f"{route} as {name}"] = status
    assert wrong == {}


def test_a_call_to_no_hook_is_answered_without_reading_its_body(address: str) -> None:
    """The body is never awaited for an address that is not a hook: a client that claims a
    large body and sends none is answered at once, not left holding a thread."""
    host, port = address.removeprefix("http://").split(":")
    with socket.create_connection((host, int(port)), timeout=5) as connection:
        connection.sendall(b"POST /hooks/" + b"a" * 30 + b" HTTP/1.1\r\nHost: "
                           + f"{host}:{port}".encode() + b"\r\nContent-Length: 900000\r\n\r\n")
        answer = connection.recv(200)
    assert answer.startswith(b"HTTP/1.") and b" 404 " in answer


@pytest.fixture
def tight_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    import antsible.server as server_module
    monkeypatch.setattr(server_module, "LAUNCHES_PER_WINDOW", 2)
    monkeypatch.setattr(server_module, "VAULT_WRITES_PER_WINDOW", 1)


def test_one_person_launches_and_writes_secrets_only_so_often(tight_limits: None,
                                                              address: str) -> None:
    runner, editor = cookie(address, "runner"), cookie(address, "editor")
    launch = {"org": "web", "project": "site", "template": "hello"}
    assert [request(f"{address}/api/launch", launch, Cookie=runner)[0] for _ in range(3)] \
        == [202, 202, 429]
    # Running it again counts too; another person has room of their own.
    assert request(f"{address}/api/runs/again", {"org": "web", "run": "none"},
                   Cookie=runner)[0] == 429
    assert request(f"{address}/api/launch", launch, Cookie=editor)[0] == 202
    secret = {"org": "web", "name": "deploy", "values": {"secret": "Zq8-unguessable-Wx"}}
    assert [request(f"{address}/api/credentials/set", secret, Cookie=editor)[0]
            for _ in range(2)][1] == 429
