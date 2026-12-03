"""Deleting runs: only finished runs, only where a person may delete, and recorded."""

# =============================================================================
# Imports
# =============================================================================

from http    import HTTPStatus
from pathlib import Path
from typing  import Any

import pytest

from ansible_log_viewer.activity       import ActivityLog
from ansible_log_viewer.auth.identity  import Identity
from ansible_log_viewer.config.watcher import ConfigWatcher
from ansible_log_viewer.org_routes     import OrgRoutes
from ansible_log_viewer.run_history    import RunHistory
from ansible_log_viewer.runs           import RunStore

from test_config     import write
from test_home       import recorded
from test_org_routes import FakeAuth


# =============================================================================
# Constants
# =============================================================================

ORG = """\
name: Web
members: [pam:editor, pam:viewer]
grants:
  - to: pam:editor
    can: edit
    on: projects
  - to: pam:viewer
    can: view
    on: projects
"""

EDITOR = Identity("pam", "editor")
VIEWER = Identity("pam", "viewer")


# =============================================================================
# Helpers
# =============================================================================

@pytest.fixture
def history(tmp_path: Path) -> RunHistory:
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", ORG)
    write(root, "orgs/web/projects/site/project.yml", "name: Site\nrepository: { path: /srv }\n")
    runs = tmp_path / "runs"
    for run_id in ("20260101-000001-site", "20260101-000002-site"):
        recorded(runs, run_id, failing=0)
    recorded(runs, "20260101-000003-site", failing=None)
    auth: Any = FakeAuth()
    orgs = OrgRoutes(ConfigWatcher(root), ActivityLog(tmp_path / "state"), auth)
    return RunHistory(orgs, RunStore(runs), None)


def ids(history: RunHistory) -> list[str]:
    return sorted(run["id"] for run in history.store.list_runs())


# =============================================================================
# Tests
# =============================================================================

def test_a_finished_run_can_be_deleted(history: RunHistory, tmp_path: Path) -> None:
    reply = history.delete(EDITOR, None, {"org": "web", "runs": ["20260101-000001-site"]})
    assert reply.body == {"deleted": 1, "kept": 0}
    assert ids(history) == ["20260101-000002-site", "20260101-000003-site"]
    assert ActivityLog(tmp_path / "state").latest("web")[0]["action"] == "run.delete"


def test_running_runs_and_other_peoples_runs_are_kept(history: RunHistory) -> None:
    running = history.delete(EDITOR, None, {"org": "web", "runs": ["20260101-000003-site"]})
    assert running.status == HTTPStatus.NOT_FOUND
    refused = history.delete(VIEWER, None, {"org": "web", "runs": ["20260101-000001-site"]})
    assert refused.status == HTTPStatus.NOT_FOUND
    assert len(ids(history)) == 3
    assert history.can_delete(VIEWER, "web") == set()


def test_clearing_deletes_every_finished_run_the_person_may(history: RunHistory) -> None:
    assert history.clear(VIEWER, None, {"org": "web"}).body == {"deleted": 0}
    assert history.clear(EDITOR, None, {"org": "web"}).body == {"deleted": 2}
    assert ids(history) == ["20260101-000003-site"]


def test_odd_requests_are_refused(history: RunHistory) -> None:
    assert history.delete(EDITOR, None, {"org": "web", "runs": "all"}).status == \
        HTTPStatus.UNPROCESSABLE_ENTITY
    assert history.delete(EDITOR, None, {"org": "web", "runs": ["../../etc"]}).status == \
        HTTPStatus.NOT_FOUND
