"""Organization routes refuse what a person may not see, and never reveal that it exists."""

# =============================================================================
# Imports
# =============================================================================

from http    import HTTPStatus
from pathlib import Path
from typing  import Any

import pytest

from antsible.activity       import ActivityLog
from antsible.auth.identity  import Identity, any_rule_matches
from antsible.config.watcher import ConfigWatcher
from antsible.routes.orgs    import OrgRoutes

from test_config import ORG, PROJECT, write


# =============================================================================
# Constants
# =============================================================================

OTHER = ("name: Other\nmembers: [pam:stray]\n"
         "grants:\n  - to: pam:stray\n    can: admin\n    on: all\n")

SAM   = Identity("pam", "sam")
WEBBY = Identity("ldap", "webby", frozenset({"web"}))
STRAY = Identity("pam", "stray")
ADMIN = Identity("pam", "root")

RUNS = [
    {"id": "1", "organization": "web-team", "project": "website"},
    {"id": "2", "organization": "web-team", "project": None},
    {"id": "3", "organization": "other",    "project": None},
    {"id": "4", "organization": None,       "project": None},
]


# =============================================================================
# Helpers
# =============================================================================

class FakeAuth:
    """Sign-in as the routes see it: whether it is required, and who looks after the server."""

    def __init__(self, require_sign_in: bool = True) -> None:
        self.settings = {"access": {"require_sign_in": require_sign_in}}

    def is_admin(self, identity: Identity | None) -> bool:
        return identity is not None and any_rule_matches(["pam:root"], identity)


def routes(tmp_path: Path, require_sign_in: bool = True) -> OrgRoutes:
    root = tmp_path / "antsible.d"
    write(root, "orgs/web-team/org.yml", ORG)
    write(root, "orgs/web-team/projects/website/project.yml", PROJECT)
    write(root, "orgs/other/org.yml", OTHER)
    auth: Any = FakeAuth(require_sign_in)
    return OrgRoutes(ConfigWatcher(root), ActivityLog(tmp_path / "state"), auth)


def ids(runs: list[dict[str, Any]]) -> list[str]:
    return [run["id"] for run in runs]


# =============================================================================
# Tests
# =============================================================================

def test_runs_follow_grants_and_never_cross_organizations(tmp_path: Path) -> None:
    orgs = routes(tmp_path)
    assert ids(orgs.runs_in(SAM,   "web-team", RUNS)) == ["1"]
    assert ids(orgs.runs_in(WEBBY, "web-team", RUNS)) == ["1", "2"]
    assert ids(orgs.runs_in(SAM,   "other",    RUNS)) == []
    assert ids(orgs.runs_in(STRAY, "web-team", RUNS)) == []
    assert ids(orgs.runs_in(None,  "web-team", RUNS)) == []
    # Instance administrators enter every organization, and also see runs that have none.
    assert ids(orgs.runs_in(ADMIN, "web-team", RUNS)) == ["1", "2", "4"]
    assert ids(orgs.runs_in(ADMIN, "other",    RUNS)) == ["3", "4"]


def test_a_single_run_is_checked_the_same_way(tmp_path: Path) -> None:
    orgs = routes(tmp_path)
    assert orgs.may_see_run(SAM, "web-team", "website")
    assert not orgs.may_see_run(SAM, "web-team", None)
    assert not orgs.may_see_run(STRAY, "web-team", "website")
    assert not orgs.may_see_run(SAM, "nowhere", None)
    assert orgs.may_see_run(ADMIN, None, None)


def test_people_are_told_only_of_their_own_organizations(tmp_path: Path) -> None:
    listed = routes(tmp_path).organizations(STRAY).body["organizations"]
    assert [org["slug"] for org in listed] == ["other"]
    everything = routes(tmp_path).organizations(ADMIN).body["organizations"]
    assert sorted(org["slug"] for org in everything) == ["other", "web-team"]
    assert all(org["admin"] for org in everything)


@pytest.mark.parametrize("path", [
    "orgs/other/org.yml", "../settings.json", "/etc/passwd", "orgs/web-team/../other/org.yml",
])
def test_files_outside_what_a_person_may_read_are_not_found(tmp_path: Path, path: str) -> None:
    reply = routes(tmp_path).config_file(WEBBY, "web-team", path)
    assert reply.status == HTTPStatus.NOT_FOUND


def test_project_files_need_the_project_and_organization_files_the_whole(tmp_path: Path) -> None:
    orgs = routes(tmp_path)
    seen = [file["path"] for file in orgs.config_overview(SAM, "web-team").body["files"]]
    assert seen == ["orgs/web-team/projects/website/project.yml"]
    assert orgs.config_file(WEBBY, "web-team", "orgs/web-team/org.yml").body["text"] == ORG
    assert orgs.config_overview(STRAY, "web-team").status == HTTPStatus.NOT_FOUND


def test_activity_is_for_administrators_and_refusals_are_recorded(tmp_path: Path) -> None:
    orgs = routes(tmp_path)
    assert orgs.activity_of(WEBBY, "web-team").status == HTTPStatus.NOT_FOUND
    assert orgs.activity_of(STRAY, "other").status == HTTPStatus.OK
    assert orgs.activity_of(SAM, "other").status == HTTPStatus.NOT_FOUND
    assert ActivityLog(tmp_path / "state").latest("web-team")[0]["action"] == "refused"


def test_with_sign_in_off_the_one_user_sees_everything(tmp_path: Path) -> None:
    orgs = routes(tmp_path, require_sign_in=False)
    assert ids(orgs.runs_in(None, "web-team", RUNS)) == ["1", "2", "4"]
    assert orgs.organizations(None).body["admin"]
