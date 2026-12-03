"""Guessing secrets by their masks: a launch or inventory change holding a secret its run would
hide is refused and noted; a few in a day pause the person until an administrator lets them go
on; refusals count the same."""

# =============================================================================
# Imports
# =============================================================================

from http    import HTTPStatus
from pathlib import Path
from typing  import Any

import pytest

from antsible.activity       import ActivityLog
from antsible.auth.identity  import Identity
from antsible.config.watcher import ConfigWatcher
from antsible.config.edits   import ConfigEdits, fingerprint
from antsible.routes.launch  import LaunchRoutes
from antsible.routes.orgs    import OrgRoutes
from antsible.routes.probes  import ProbeRoutes
from antsible.probes         import PROBES_BEFORE_PAUSE, ProbeGuard, matches_secret
from antsible.projects       import ProjectFiles
from antsible.running        import Runner
from antsible.vault.store    import Vault

from test_config      import write
from test_routes_orgs import FakeAuth


# =============================================================================
# Constants
# =============================================================================

SECRET = "tidal-heron-42"
PAT    = Identity("pam", "pat")
BOSS   = Identity("pam", "boss")
VIEWER = Identity("pam", "viewer")
ORG = """\
name: Web
members: [pam:pat, pam:boss, pam:viewer]
grants:
  - { to: pam:pat, can: edit, on: all }
  - { to: pam:boss, can: admin, on: all }
  - { to: pam:viewer, can: view, on: all }
"""
BODY = {"org": "web", "project": "site", "template": "deploy"}


# =============================================================================
# Helpers
# =============================================================================

@pytest.fixture
def setup(tmp_path: Path) -> tuple[LaunchRoutes, ConfigEdits, ProbeRoutes]:
    site = tmp_path / "site"
    write(site, "site.yml", "- hosts: all\n  tasks: []\n")
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", ORG)
    write(root, "orgs/web/credentials.yml", "credentials:\n  api: { kind: token }\n")
    write(root, "orgs/web/projects/site/project.yml",
          f"name: Site\nrepository: {{ path: {site} }}\n")
    write(root, "orgs/web/projects/site/templates/deploy.yml",
          "name: Deploy\nplaybook: site.yml\ninventory: inventory.ini\ncredentials: [api]\n"
          "ask: [limit, vars]\n")
    write(root, "orgs/web/inventories/web/inventory.yml", "name: Web\n")
    write(root, "orgs/web/inventories/web/hosts/hosts.yml", "all:\n  hosts:\n    web1: {}\n")
    watcher = ConfigWatcher(root)
    assert watcher.config.problems == []
    auth: Any = FakeAuth()
    orgs   = OrgRoutes(watcher, ActivityLog(tmp_path / "state"), auth)
    runner = Runner(tmp_path / "runs", tmp_path / "state", Vault(tmp_path / "state", None),
                    ProjectFiles(tmp_path / "state"), lambda _: {})
    runner.launch_secrets = lambda _launch: [SECRET]  # type: ignore[method-assign]
    guard = ProbeGuard(tmp_path / "state", orgs.activity)
    launches = LaunchRoutes(orgs, runner)
    launches.guard = guard
    edits = ConfigEdits(orgs)
    edits.guard, edits.org_secrets = guard, lambda _slug: [SECRET]
    return launches, edits, ProbeRoutes(orgs, guard)


def preview(launches: LaunchRoutes, limit: str) -> Any:
    return launches.preview(PAT, None, {**BODY, "values": {"limit": limit}})


# =============================================================================
# Tests
# =============================================================================

def test_a_secret_is_found_inside_any_value() -> None:
    assert matches_secret({"vars": {"x": [f"a-{SECRET.upper()}-b"]}}, [SECRET])
    assert not matches_secret({"limit": "web1"}, [SECRET, "abc"])


def test_guessing_by_launch_values_pauses_the_guesser(setup: Any) -> None:
    launches, _, probes = setup
    for _ in range(PROBES_BEFORE_PAUSE):
        refused = preview(launches, f"web1,{SECRET}")
        assert refused.status == HTTPStatus.UNPROCESSABLE_ENTITY
        assert SECRET not in str(refused.body)
    # Paused: even a harmless launch waits for an administrator.
    assert preview(launches, "web1").status == HTTPStatus.FORBIDDEN
    listed = probes.paused_of(BOSS, "web").body["paused"]
    assert [item["person"] for item in listed] == ["pam:pat"]
    assert probes.paused_of(PAT, "web").status == HTTPStatus.NOT_FOUND
    assert probes.release(BOSS, None, {"org": "web", "person": "pam:pat"}).status == HTTPStatus.OK
    assert preview(launches, "web1").status != HTTPStatus.FORBIDDEN
    log = [entry["action"] for entry in launches.orgs.activity.latest("web")]
    assert log.count("secret.probe") == PROBES_BEFORE_PAUSE and "secret.release" in log


def test_an_inventory_holding_a_secret_is_refused(setup: Any) -> None:
    _, edits, _ = setup
    path = "orgs/web/inventories/web/hosts/hosts.yml"
    current = (edits.root / path).read_text()
    reply = edits.save(PAT, None, {"path": path, "base": fingerprint(current),
                                   "text": f"all:\n  hosts:\n    {SECRET}: {{}}\n"})
    assert reply.status == HTTPStatus.UNPROCESSABLE_ENTITY
    assert (edits.root / path).read_text() == current
    fine = edits.save(PAT, None, {"path": path, "base": fingerprint(current),
                                  "text": "all:\n  hosts:\n    web2: {}\n"})
    assert fine.status == HTTPStatus.OK, fine.body


def test_a_secret_is_found_in_the_forms_the_log_would_mask() -> None:
    """The log masks a secret's base64, URL and JSON forms too, so a guess typed in one of
    those forms is a probe just the same."""
    import base64
    import urllib.parse
    encoded = base64.b64encode(SECRET.encode()).decode()
    for form in (encoded, encoded.rstrip("="), urllib.parse.quote(SECRET + "/", safe="")):
        assert matches_secret({"limit": f"web1,{form}"}, [SECRET]), form


def test_guesses_that_miss_are_counted_too(setup: Any) -> None:
    """A guess that misses costs nothing in hits, so typed values are also limited by how much
    is tried in an hour: many guesses in one value, or many requests, are refused."""
    launches, _, _ = setup
    long_guess = ",".join(f"guess{number:05d}xyz" for number in range(35))
    refused = None
    for _ in range(60):
        refused = preview(launches, long_guess)
        if refused.status == HTTPStatus.TOO_MANY_REQUESTS:
            break
    assert refused is not None and refused.status == HTTPStatus.TOO_MANY_REQUESTS
    # Other people are not held up by it.
    assert launches.preview(BOSS, None, {**BODY, "values": {"limit": "web1"}}).status \
        != HTTPStatus.TOO_MANY_REQUESTS


def test_a_viewer_previews_only_the_template_as_it_is(setup: Any) -> None:
    launches, _, _ = setup
    assert launches.preview(VIEWER, None, dict(BODY)).status == HTTPStatus.OK
    changed = launches.preview(VIEWER, None, {**BODY, "values": {"limit": "web1"}})
    assert changed.status == HTTPStatus.NOT_FOUND
