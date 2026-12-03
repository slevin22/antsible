"""Deleting a whole organization: administrators only, its name typed, nothing running, and
then nothing of it left; the other organizations untouched."""

# =============================================================================
# Imports
# =============================================================================

import json

from http    import HTTPStatus
from pathlib import Path

from ansible_log_viewer.auth.identity import Identity
from ansible_log_viewer.events        import EVENTS_FILE
from ansible_log_viewer.org_removal   import OrgRemoval
from ansible_log_viewer.runs          import RunStore

from test_org_routes import routes


# =============================================================================
# Constants
# =============================================================================

ROOT  = Identity("pam", "root")
OTHER = Identity("pam", "sam")


# =============================================================================
# Helpers
# =============================================================================

def a_run(runs: Path, run_id: str, organization: str, ended: bool = True) -> None:
    folder = runs / run_id
    folder.mkdir(parents=True)
    events = [{"type": "run_start", "t": 1.0, "playbook": "site.yml", "organization": organization,
               "pid": 1}]
    if ended:
        events.append({"type": "run_end", "t": 2.0, "outcome": "finished"})
    (folder / EVENTS_FILE).write_text("".join(json.dumps(event) + "\n" for event in events))


def setup(tmp_path: Path) -> tuple[OrgRemoval, Path]:
    orgs  = routes(tmp_path, require_sign_in=False)
    state = tmp_path / "state"
    for slug in ("web-team", "other"):
        (state / "orgs" / slug).mkdir(parents=True, exist_ok=True)
        (state / "orgs" / slug / "vault.db").write_text("sealed")
    a_run(tmp_path / "runs", "20261203-100000-site-1", "web-team")
    a_run(tmp_path / "runs", "20261203-100001-site-1", "other")
    return OrgRemoval(orgs, RunStore(tmp_path / "runs"), None, state), tmp_path


# =============================================================================
# Tests
# =============================================================================

def test_only_administrators_who_type_its_name_delete_an_organization(tmp_path: Path) -> None:
    removal, root = setup(tmp_path)
    name = removal.orgs.watcher.config.organizations["web-team"].name
    assert removal.delete(OTHER, 1, {"org": "web-team", "confirm": name}).status == \
        HTTPStatus.NOT_FOUND
    wrong = removal.delete(ROOT, 1, {"org": "web-team", "confirm": "web team"})
    assert wrong.status == HTTPStatus.UNPROCESSABLE_ENTITY and name in wrong.body["error"]
    for slug in ("../other", "nowhere", ""):
        assert removal.delete(ROOT, 1, {"org": slug, "confirm": slug}).status == \
            HTTPStatus.NOT_FOUND
    assert (root / "antsible.d/orgs/web-team/org.yml").is_file()


def test_deleting_leaves_nothing_of_it_and_the_others_whole(tmp_path: Path) -> None:
    removal, root = setup(tmp_path)
    name  = removal.orgs.watcher.config.organizations["web-team"].name
    reply = removal.delete(ROOT, 1, {"org": "web-team", "confirm": name})
    assert reply.status == HTTPStatus.OK and reply.body["runs"] == 1
    assert not (root / "antsible.d/orgs/web-team").exists()
    assert not (root / "state/orgs/web-team").exists()
    assert [run["id"] for run in removal.store.list_runs()] == ["20261203-100001-site-1"]
    assert (root / "state/orgs/other/vault.db").is_file()
    assert "web-team" not in removal.orgs.watcher.config.organizations


def test_an_organization_with_runs_going_is_kept(tmp_path: Path) -> None:
    removal, root = setup(tmp_path)
    a_run(root / "runs", "20261203-100002-site-1", "web-team", ended=False)
    name = removal.orgs.watcher.config.organizations["web-team"].name
    reply = removal.delete(ROOT, 1, {"org": "web-team", "confirm": name})
    assert reply.status == HTTPStatus.CONFLICT
    assert (root / "antsible.d/orgs/web-team/org.yml").is_file()
