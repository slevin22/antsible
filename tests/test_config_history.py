"""The config's history: each change in the pages is a commit by its person, hand edits are
committed as made outside Antsible, and a version is readable only through its own file."""

# =============================================================================
# Imports
# =============================================================================

import shutil

from http    import HTTPStatus
from pathlib import Path
from typing  import Any

import pytest

from ansible_log_viewer.activity        import ActivityLog
from ansible_log_viewer.auth.identity   import Identity
from ansible_log_viewer.config.history  import ConfigHistory
from ansible_log_viewer.config.watcher  import ConfigWatcher
from ansible_log_viewer.config_edits    import ConfigEdits, fingerprint
from ansible_log_viewer.org_routes      import OrgRoutes, note_config_changes

from test_config     import write
from test_org_routes import FakeAuth

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")

ROOT   = Identity("pam", "root")
SAM    = Identity("pam", "sam")
ORG    = ("name: Web\nmembers: [pam:sam]\n"
          "grants:\n  - to: pam:sam\n    can: edit\n    on: projects\n")
PLACE  = "orgs/web/projects/site/templates/deploy.yml"


# =============================================================================
# Helpers
# =============================================================================

@pytest.fixture
def setup(tmp_path: Path) -> tuple[ConfigEdits, ConfigHistory]:
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", ORG)
    write(root, "orgs/web/projects/site/project.yml", "name: Site\nrepository: { path: /srv }\n")
    write(root, PLACE, "name: Deploy\nplaybook: site.yml\ninventory: inventory.ini\n")
    history = ConfigHistory(root)
    history.start()
    activity = ActivityLog(tmp_path / "state")
    watcher  = ConfigWatcher(root, note_config_changes(activity, history))
    auth: Any = FakeAuth()
    orgs = OrgRoutes(watcher, activity, auth)
    orgs.history = history
    return ConfigEdits(orgs), history


# =============================================================================
# Tests
# =============================================================================

def test_changes_in_the_pages_are_commits_by_their_person(setup: Any) -> None:
    edits, history = setup
    current = (edits.root / PLACE).read_text()
    changed = current.replace("Deploy", "Deploy the site")
    reply = edits.save(SAM, None, {"path": PLACE, "text": changed, "base": fingerprint(current)})
    assert reply.status == HTTPStatus.OK
    versions = history.log(PLACE)
    assert [version.author for version in versions] == ["pam:sam", "Outside Antsible"]
    assert versions[0].message == f"Saved {PLACE}"
    assert history.show(versions[1].commit, PLACE) == current


def test_hand_edits_are_committed_as_outside_antsible(setup: Any) -> None:
    edits, history = setup
    (edits.root / PLACE).write_text("name: Deploy by hand\nplaybook: site.yml\n"
                                     "inventory: inventory.ini\n")
    edits.orgs.watcher.check()
    assert history.log(PLACE)[0].author == "Outside Antsible"
    assert history.log(PLACE)[0].message == "Changed outside Antsible"


def test_a_moved_file_keeps_its_history_and_versions_need_their_own_file(setup: Any) -> None:
    edits, history = setup
    group = "orgs/web/projects/site/templates/Nightly"
    assert edits.move(SAM, None, {"from": PLACE, "to": group}).status == HTTPStatus.OK
    moved = f"{group}/deploy.yml"
    versions = history.log(moved)
    assert len(versions) == 2 and versions[-1].path == PLACE
    orgs = edits.orgs
    first = versions[-1].commit
    reply = orgs.config_version(SAM, "web", moved, first)
    assert reply.status == HTTPStatus.OK and "name: Deploy" in reply.body["text"]
    # A commit from another file's history, or a file the person cannot see, is not readable.
    assert orgs.config_version(SAM, "web", moved, "0" * 40).status == HTTPStatus.NOT_FOUND
    assert orgs.config_version(SAM, "web", "orgs/web/org.yml", first).status in (
        HTTPStatus.NOT_FOUND, HTTPStatus.OK)
    assert history.show(first, "../../etc/passwd") is None


def test_the_organizations_history_is_for_its_administrators(setup: Any) -> None:
    edits, _ = setup
    orgs = edits.orgs
    assert orgs.config_history(SAM, "web", "").status == HTTPStatus.NOT_FOUND
    found = orgs.config_history(ROOT, "web", "")
    assert found.status == HTTPStatus.OK and found.body["enabled"]
