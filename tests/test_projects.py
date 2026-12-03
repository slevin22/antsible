"""Projects: finding playbooks, folder and Git projects, and who may see and sync them."""

# =============================================================================
# Imports
# =============================================================================

import shutil
import subprocess
import time

from http    import HTTPStatus
from pathlib import Path
from typing  import Any

import pytest

from ansible_log_viewer.activity        import ActivityLog
from ansible_log_viewer.auth.identity   import Identity
from ansible_log_viewer.config.model    import Project
from ansible_log_viewer.config.watcher  import ConfigWatcher
from ansible_log_viewer.git_sync        import GitFailed, fetch
from ansible_log_viewer.org_routes      import OrgRoutes
from ansible_log_viewer.project_routes  import ProjectRoutes
from ansible_log_viewer.projects        import IN_PLACE, ProjectFiles, plays_of

from test_config     import write
from test_org_routes import FakeAuth


# =============================================================================
# Constants
# =============================================================================

PLAYBOOK = """\
- name: Configure web servers
  hosts: web
  vars:
    secret: !vault |
      $ANSIBLE_VAULT;1.1;AES256
      6162
  tasks: []
- import_playbook: database.yml
"""

ORG = """\
name: Web team
members: [pam:sam, pam:viewer]
grants:
  - to: pam:sam
    can: run
    on: projects
  - to: pam:viewer
    can: view
    on: project:Local
"""

SAM    = Identity("pam", "sam")
VIEWER = Identity("pam", "viewer")
HAS_GIT = shutil.which("git") is not None


# =============================================================================
# Helpers
# =============================================================================

def routes(tmp_path: Path, folder: Path) -> ProjectRoutes:
    root = tmp_path / "antsible.d"
    write(root, "orgs/web-team/org.yml", ORG)
    write(root, "orgs/web-team/projects/local/project.yml",
          f"name: Local\nrepository: {{ path: {folder} }}\n")
    write(root, "orgs/web-team/projects/remote/project.yml",
          "name: Remote\nrepository: { git: https://git.example.com/web.git }\n")
    auth: Any = FakeAuth()
    orgs = OrgRoutes(ConfigWatcher(root), ActivityLog(tmp_path / "state"), auth)
    return ProjectRoutes(orgs, ProjectFiles(tmp_path / "state"))


def git(*arguments: str, cwd: Path) -> None:
    subprocess.run(["git", *arguments], cwd=cwd, check=True, capture_output=True)


# =============================================================================
# Playbooks
# =============================================================================

def test_playbooks_are_found_without_running_their_yaml() -> None:
    assert plays_of(PLAYBOOK) == ("Configure web servers", "(imports database.yml)")
    assert plays_of("- hosts: all\n") == ("",)


@pytest.mark.parametrize("text", ["name: not a playbook\n", "- just: a list\n", "[", "", "- 1\n"])
def test_other_yaml_is_not_a_playbook(text: str) -> None:
    assert plays_of(text) is None


def test_folder_projects_are_read_in_place(tmp_path: Path) -> None:
    folder = tmp_path / "site"
    write(folder, "site.yml", PLAYBOOK)
    write(folder, "playbooks/patch.yml", "- name: Patch\n  hosts: all\n")
    write(folder, "vars.yml", "a: 1\n")
    reply = routes(tmp_path, folder).project(SAM, "web-team", "local")
    assert [book["path"] for book in reply.body["playbooks"]] == ["site.yml", "playbooks/patch.yml"]
    assert reply.body["repositories"][0]["status"]["state"] == IN_PLACE
    assert not reply.body["can_sync"]


def test_a_playbook_can_be_read_but_no_other_file(tmp_path: Path) -> None:
    folder = tmp_path / "site"
    write(folder, "site.yml", PLAYBOOK)
    write(folder, "vars.yml", "secret: 1\n")
    found = routes(tmp_path, folder)
    reply = found.playbook(SAM, "web-team", "local", "main", "site.yml")
    assert reply.body["plays"][0] == "Configure web servers" and "hosts" in reply.body["text"]
    for path in ("vars.yml", "../site/site.yml", "/etc/passwd"):
        assert found.playbook(SAM, "web-team", "local", "main", path).status == HTTPStatus.NOT_FOUND
    other = found.playbook(SAM, "web-team", "local", "other", "site.yml")
    assert other.status == HTTPStatus.NOT_FOUND


def test_a_project_can_have_several_repositories(tmp_path: Path) -> None:
    write(tmp_path / "app", "site.yml", PLAYBOOK)
    write(tmp_path / "roles", "check.yml", "- hosts: all\n")
    root = tmp_path / "antsible.d"
    write(root, "orgs/web-team/org.yml",
          "name: Web team\nmembers: [pam:sam]\ngrants:\n  - to: pam:sam\n    can: run\n"
          "    on: projects\n")
    write(root, "orgs/web-team/projects/both/project.yml",
          f"name: Both\nrepositories:\n  app: {{ path: {tmp_path / 'app'} }}\n"
          f"  roles: {{ path: {tmp_path / 'roles'} }}\n")
    auth: Any = FakeAuth()
    orgs  = OrgRoutes(ConfigWatcher(root), ActivityLog(tmp_path / "state"), auth)
    reply = ProjectRoutes(orgs, ProjectFiles(tmp_path / "state")).project(SAM, "web-team", "both")
    assert [repository["name"] for repository in reply.body["repositories"]] == ["app", "roles"]
    assert [(book["repository"], book["path"]) for book in reply.body["playbooks"]] == [
        ("app", "site.yml"), ("roles", "check.yml")]


def test_repository_and_repositories_are_not_given_together(tmp_path: Path) -> None:
    root = tmp_path / "antsible.d"
    write(root, "orgs/web-team/org.yml", ORG)
    write(root, "orgs/web-team/projects/odd/project.yml",
          "name: Odd\nrepository: { path: /srv }\nrepositories: { a: { path: /srv } }\n")
    problems = [problem.message for problem in ConfigWatcher(root).config.problems]
    assert any("not both" in message or "either" in message for message in problems)


# =============================================================================
# Access
# =============================================================================

def test_projects_follow_grants(tmp_path: Path) -> None:
    project_routes = routes(tmp_path, tmp_path)
    names = [p["name"] for p in project_routes.projects_of(SAM, "web-team").body]
    assert names == ["Local", "Remote"]
    assert [p["name"] for p in project_routes.projects_of(VIEWER, "web-team").body] == ["Local"]
    assert project_routes.project(VIEWER, "web-team", "remote").status == HTTPStatus.NOT_FOUND


def test_syncing_needs_run_and_a_git_project(tmp_path: Path) -> None:
    project_routes = routes(tmp_path, tmp_path)
    refused = project_routes.sync(VIEWER, None, {"org": "web-team", "project": "remote"})
    assert refused.status == HTTPStatus.NOT_FOUND
    folder = project_routes.sync(SAM, None, {"org": "web-team", "project": "local"})
    assert folder.status == HTTPStatus.CONFLICT


# =============================================================================
# Git
# =============================================================================

@pytest.mark.skipif(not HAS_GIT, reason="git is not installed here")
def test_local_paths_and_odd_protocols_are_refused(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    git("init", "-q", "-b", "main", cwd=source)
    for address in (str(source), f"file://{source}", "ext::sh -c touch% /tmp/pwned"):
        with pytest.raises(GitFailed):
            fetch(address, "main", tmp_path / "checkout")
    assert not Path("/tmp/pwned").exists()


@pytest.mark.skipif(not HAS_GIT, reason="git is not installed here")
def test_a_failed_sync_is_recorded_with_gits_reason(tmp_path: Path) -> None:
    files   = ProjectFiles(tmp_path / "state")
    project = Project(slug="site", name="Site", description="", owner=None,
                      repositories={"main": {"git": "https://127.0.0.1:9/nothing.git"}}, file="")
    assert files.sync("web-team", project)
    for _ in range(100):
        if files.status("web-team", project, "main").state != "syncing":
            break
        time.sleep(0.1)
    status = files.status("web-team", project, "main")
    assert status.state == "failed"
    assert status.message
