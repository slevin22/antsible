"""Access checks and the activity log, without a server."""

# =============================================================================
# Imports
# =============================================================================

import json
import stat

from pathlib import Path

import pytest

from ansible_log_viewer.access        import (WHOLE_ORGANIZATION, Thing, can, is_member,
                                              organizations_for)
from ansible_log_viewer.activity      import ActivityLog
from ansible_log_viewer.auth.identity import Identity
from ansible_log_viewer.config.loader import load_config

from test_config import ORG, PROJECT, write


# =============================================================================
# Constants
# =============================================================================

SAM    = Identity("pam", "sam")
WEBBY  = Identity("ldap", "webby", frozenset({"web"}))
STRAY  = Identity("pam", "stray")
SITE   = Thing("project", "Website")
DEPLOY = Thing("template", "Deploy", project="Website")


# =============================================================================
# Helpers
# =============================================================================

@pytest.fixture
def config_root(tmp_path: Path) -> Path:
    write(tmp_path, "orgs/web-team/org.yml", ORG)
    write(tmp_path, "orgs/web-team/projects/website/project.yml", PROJECT)
    return tmp_path


# =============================================================================
# Access
# =============================================================================

def test_access_follows_grants_and_teams(config_root: Path) -> None:
    organization = load_config(config_root).organizations["web-team"]
    assert can(organization, SAM, "run", SITE)
    assert can(organization, SAM, "run", DEPLOY)
    assert not can(organization, SAM, "edit", SITE)
    assert not can(organization, SAM, "view", WHOLE_ORGANIZATION)
    assert can(organization, WEBBY, "view", DEPLOY)
    assert not can(organization, WEBBY, "run", DEPLOY)


def test_non_members_get_nothing(config_root: Path) -> None:
    organization = load_config(config_root).organizations["web-team"]
    assert not is_member(organization, STRAY)
    assert not is_member(organization, None)
    assert not can(organization, None, "view", SITE)


def test_people_see_only_their_organizations(config_root: Path) -> None:
    write(config_root, "orgs/other/org.yml", "name: Other\nmembers: [pam:stray]\n")
    config = load_config(config_root)
    assert [org.slug for org in organizations_for(config, SAM)] == ["web-team"]
    assert [org.slug for org in organizations_for(config, STRAY)] == ["other"]


# =============================================================================
# Activity
# =============================================================================

def test_activity_is_private_newest_first_and_one_line_per_entry(tmp_path: Path) -> None:
    log = ActivityLog(tmp_path)
    log.record("web-team", "pam:sam", "config.loaded", detail="first")
    log.record("web-team", "pam:sam", "refused", detail="line one\nforged entry")
    entries = log.latest("web-team")
    assert [entry["detail"] for entry in entries] == ["line one\nforged entry", "first"]

    path = tmp_path / "orgs" / "web-team" / "activity.jsonl"
    assert len(path.read_text(encoding="utf-8").splitlines()) == 2
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert log.latest("other") == []
    assert json.loads(path.read_text(encoding="utf-8").splitlines()[0])["action"] == "config.loaded"


def test_grants_on_all_projects_cover_what_is_inside_them(config_root: Path) -> None:
    write(config_root, "orgs/web-team/org.yml",
          "name: Web team\nmembers: [pam:sam]\nteams:\n  web-ops: [pam:other]\n"
          "grants:\n  - to: pam:sam\n    can: run\n    on: projects\n")
    organization = load_config(config_root).organizations["web-team"]
    assert can(organization, SAM, "run", DEPLOY)
    assert not can(organization, SAM, "view", Thing("key", "deploy"))
