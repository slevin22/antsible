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

from antsible.activity        import ActivityLog
from antsible.auth.identity   import Identity
from antsible.config.model    import Project
from antsible.config.watcher  import ConfigWatcher
from antsible.git_sync        import GitFailed, fetch
from antsible.routes.orgs     import OrgRoutes
from antsible.routes.projects import ProjectRoutes
from antsible.projects        import IN_PLACE, MISSING, ProjectFiles, plays_of

from test_config     import write
from test_routes_orgs import FakeAuth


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


def test_a_folder_that_is_not_there_says_so_rather_than_to_sync(tmp_path: Path) -> None:
    orgs  = routes(tmp_path, tmp_path / "Site-with-a-typo")
    reply = orgs.project(SAM, "web-team", "local")
    status = reply.body["repositories"][0]["status"]
    assert status["state"] == MISSING and "folder is not there" in status["message"]
    layout = orgs.layout(SAM, "web-team", "local", "")
    assert layout.status == HTTPStatus.CONFLICT and "sync" not in layout.body["error"]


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


def test_links_in_a_repository_cannot_reach_outside_it(tmp_path: Path) -> None:
    """A repository's author could commit links into another organization's checkout, or to
    any file the server can read: nothing found through a link that leaves the repository is
    listed, read or used, and an ansible.cfg that is such a link is not read."""
    elsewhere = tmp_path / "other-org-checkout"
    write(elsewhere, "playbooks/secret.yml", "- name: Theirs\n  hosts: all\n")
    write(elsewhere, "theirs.yml", "- name: Theirs too\n  hosts: all\n")
    write(elsewhere, "ansible.cfg", "[defaults]\ninventory = ./hosts\n")
    folder = tmp_path / "site"
    write(folder, "site.yml", PLAYBOOK)
    (folder / "playbooks").symlink_to(elsewhere / "playbooks", target_is_directory=True)
    (folder / "linked.yml").symlink_to(elsewhere / "theirs.yml")
    (folder / "ansible.cfg").symlink_to(elsewhere / "ansible.cfg")
    found = routes(tmp_path, folder)
    reply = found.project(SAM, "web-team", "local")
    assert [book["path"] for book in reply.body["playbooks"]] == ["site.yml"]
    for path in ("linked.yml", "playbooks/secret.yml"):
        assert found.playbook(SAM, "web-team", "local", "main", path).status \
            == HTTPStatus.NOT_FOUND

    from antsible.layouts             import scan
    from antsible.running.ansible_cfg import read_project_config
    assert scan(folder)["ansible_cfg"] == {}
    assert read_project_config(folder).ignored == ["ansible.cfg (it links outside the repository)"]
    (folder / "ansible.cfg").unlink()
    write(folder, "ansible.cfg", "[defaults]\nroles_path = ../other-org-checkout:roles\n")
    (elsewhere / "roles").mkdir()
    assert "../other-org-checkout" not in str(scan(folder))


def test_checkouts_keep_links_as_plain_files() -> None:
    from antsible.git_sync import SAFE_SETTINGS
    assert "core.symlinks=false" in SAFE_SETTINGS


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


def test_parsed_playbooks_are_cached_until_the_file_changes(tmp_path: Path,
                                                            monkeypatch: pytest.MonkeyPatch,
                                                            ) -> None:
    import antsible.projects as projects
    place = tmp_path / "playbooks"
    place.mkdir()
    book = place / "site.yml"
    book.write_text(PLAYBOOK)
    calls = []
    real  = projects.plays_of
    monkeypatch.setattr(projects, "plays_of", lambda text: (calls.append(1), real(text))[1])
    first = ProjectFiles._playbooks_in("r", tmp_path, place, 10)
    again = ProjectFiles._playbooks_in("r", tmp_path, place, 10)
    assert first == again and first[0].plays == real(PLAYBOOK) and len(calls) == 1
    book.write_text("- hosts: all\n  name: Other\n")
    changed = ProjectFiles._playbooks_in("r", tmp_path, place, 10)
    assert changed[0].plays == ("Other",) and len(calls) == 2


def test_a_playbook_is_changed_only_in_a_folder_project_by_those_who_may(tmp_path: Path) -> None:
    from antsible.activity       import ActivityLog
    from antsible.auth.identity  import Identity
    from antsible.config.watcher import ConfigWatcher
    from antsible.routes.orgs    import OrgRoutes
    from antsible.routes.projects import ProjectRoutes
    from test_config      import write as write_file
    from test_routes_orgs import FakeAuth
    folder = tmp_path / "site"
    folder.mkdir()
    (folder / "site.yml").write_text("- hosts: all\n  tasks: []\n")
    root = tmp_path / "antsible.d"
    write_file(root, "orgs/web/org.yml", "name: Web\nmembers: [pam:root, pam:sam]\ngrants:\n"
                                         "  - { to: pam:root, can: admin, on: all }\n"
                                         "  - { to: pam:sam, can: run, on: all }\n")
    write_file(root, "orgs/web/projects/site/project.yml",
               f"name: Site\nrepository: {{ path: {folder} }}\n")
    orgs   = OrgRoutes(ConfigWatcher(root), ActivityLog(tmp_path / "activity"), FakeAuth())
    routes = ProjectRoutes(orgs, ProjectFiles(tmp_path / "state"))
    root_person, sam = Identity("pam", "root"), Identity("pam", "sam")
    shown = routes.playbook(root_person, "web", "site", "main", "site.yml").body
    assert shown["writable"] and shown["why"] == ""
    assert not routes.playbook(sam, "web", "site", "main", "site.yml").body["writable"]
    ask = {"org": "web", "project": "site", "repository": "main", "path": "site.yml"}
    bad = routes.check_playbook(root_person, None, {**ask, "text": "just: a mapping\n"}).body
    assert "list of plays" in bad["problems"][0]["message"]
    vaulted = ("- hosts: all\n  vars:\n    secret: !vault |\n"
               "      $ANSIBLE_VAULT;1.1;AES256\n      61\n")
    assert routes.check_playbook(root_person, None, {**ask, "text": vaulted}).body["problems"] == []
    saved = routes.save_playbook(root_person, None, {**ask, "text": "- hosts: web\n",
                                                     "base": shown["base"]})
    assert saved.body == {"saved": True} and (folder / "site.yml").read_text() == "- hosts: web\n"
    assert routes.save_playbook(sam, None, {**ask, "text": "- hosts: db\n",
                                            "base": shown["base"]}).status == 409
    stale = routes.save_playbook(root_person, None, {**ask, "text": "- hosts: db\n",
                                                     "base": shown["base"]})
    assert stale.status == 409 and "changed since" in stale.body["error"]
    # Only a playbook the project's scan found: never another file of the folder.
    (folder / "notes.txt").write_text("x")
    assert routes.save_playbook(root_person, None, {**ask, "path": "notes.txt", "text": "y",
                                                    "base": ""}).status == 404


# =============================================================================
# Playbooks that do not read
# =============================================================================

BROKEN = "- name: Prepare\n  hosts: all\n  tasks:\n    - name: one\n      debug:\n  msg: a: b\n"


def test_a_playbook_that_does_not_read_is_unreadable_not_launchable(tmp_path: Path) -> None:
    folder = tmp_path / "site"
    write(folder, "site.yml", PLAYBOOK)
    write(folder, "prepare.yml", BROKEN)
    # Broken YAML that is not a list (a vars file, an inventory) is not taken for a playbook.
    write(folder, "vars.yml", "a: b: c\n")
    write(folder, "hosts.yml", "- x: [\n")
    found = routes(tmp_path, folder)
    body  = found.project(SAM, "web-team", "local").body
    assert [book["path"] for book in body["playbooks"]] == ["site.yml"]
    assert [(book["path"], book["line"]) for book in body["unreadable"]] == [("prepare.yml", 6)]
    assert "not valid YAML" in body["unreadable"][0]["message"]
    files = ProjectFiles(tmp_path / "state")
    assert all(book.problem is None for book in files._playbooks_in("main", folder, folder, 10)
               if book.path == "site.yml")


def test_an_unreadable_playbook_can_be_opened_to_be_fixed(tmp_path: Path) -> None:
    folder = tmp_path / "site"
    write(folder, "prepare.yml", BROKEN)
    found = routes(tmp_path, folder)
    shown = found.playbook(SAM, "web-team", "local", "main", "prepare.yml").body
    assert shown["plays"] == [] and shown["problems"][0]["line"] == 6
    assert "- name: Prepare" in shown["text"]


def test_a_templates_playbook_that_does_not_read_or_is_gone_is_said(tmp_path: Path) -> None:
    folder = tmp_path / "site"
    write(folder, "site.yml", PLAYBOOK)
    write(folder, "prepare.yml", BROKEN)
    files   = ProjectFiles(tmp_path / "state")
    found = routes(tmp_path, folder)
    organization = found._found(SAM, "web-team", "project.view", "local")[0]
    local = organization.projects["local"]
    assert files.playbook_problem("web-team", local, "main", "site.yml") == ""
    assert "line 6" in files.playbook_problem("web-team", local, "main", "prepare.yml")
    gone = files.playbook_problem("web-team", local, "main", "gone.yml")
    assert "not in the project's files" in gone


def test_a_playbooks_readme_is_shown_made_and_changed_only_safely(tmp_path: Path) -> None:
    from antsible.activity        import ActivityLog
    from antsible.auth.identity   import Identity
    from antsible.config.watcher  import ConfigWatcher
    from antsible.repo_files      import readme_problem
    from antsible.routes.orgs     import OrgRoutes
    from antsible.routes.projects import ProjectRoutes
    from test_config      import write as write_file
    from test_routes_orgs import FakeAuth
    folder = tmp_path / "site"
    (folder / "playbooks").mkdir(parents=True)
    (folder / "site.yml").write_text("- hosts: all\n  tasks: []\n")
    (folder / "playbooks" / "web.yml").write_text("- hosts: web\n  tasks: []\n")
    (folder / "playbooks" / "README.md").write_text("# Deploys\n")
    root = tmp_path / "antsible.d"
    write_file(root, "orgs/web/org.yml", "name: Web\nmembers: [pam:root, pam:sam]\ngrants:\n"
                                         "  - { to: pam:root, can: admin, on: all }\n"
                                         "  - { to: pam:sam, can: run, on: all }\n")
    write_file(root, "orgs/web/projects/site/project.yml",
               f"name: Site\nrepository: {{ path: {folder} }}\n")
    orgs   = OrgRoutes(ConfigWatcher(root), ActivityLog(tmp_path / "activity"), FakeAuth())
    routes = ProjectRoutes(orgs, ProjectFiles(tmp_path / "state"))
    admin, sam = Identity("pam", "root"), Identity("pam", "sam")

    def readme(person: Identity, path: str) -> dict[str, Any]:
        return routes.playbook(person, "web", "site", "main", path).body["readme"]
    # None yet: writing makes the playbook's own, beside it with its name.
    new = readme(admin, "site.yml")
    assert (new["kind"], new["path"], new["writable"]) == ("new", "site.md", True)
    assert not readme(sam, "site.yml")["writable"]
    ask = {"org": "web", "project": "site", "repository": "main", "path": "site.yml"}
    assert routes.save_readme(sam, None, {**ask, "text": "x", "base": ""}).status == 409
    assert routes.save_readme(admin, None, {**ask, "text": "# Site\n", "base": ""}).body == \
        {"saved": True, "path": "site.md"}
    own = readme(admin, "site.yml")
    assert (own["kind"], own["text"]) == ("own", "# Site\n")
    assert oct((folder / "site.md").stat().st_mode & 0o111) == "0o0"
    stale = routes.save_readme(admin, None, {**ask, "text": "y", "base": "old"})
    assert stale.status == 409 and "changed since" in stale.body["error"]
    # Without one of its own, the folder's README.md, which writing changes.
    shown = readme(admin, "playbooks/web.yml")
    assert (shown["kind"], shown["path"], shown["text"]) == ("folder", "playbooks/README.md",
                                                             "# Deploys\n")
    # A readme that is a link out of the repository is never read, nor written through.
    (folder / "playbooks" / "web.md").symlink_to(tmp_path / "secret.txt")
    (tmp_path / "secret.txt").write_text("secret")
    assert readme(admin, "playbooks/web.yml")["text"] == "# Deploys\n"
    assert readme_problem(folder, folder / "playbooks" / "web.md") != ""
    assert readme_problem(folder, folder / "notes.txt") == "A readme is a Markdown (.md) file."
    assert readme_problem(folder, tmp_path / "elsewhere.md") != ""
    # A playbook the scan did not find has no readme to change.
    assert routes.save_readme(admin, None, {**ask, "path": "../x.yml", "text": "z",
                                            "base": ""}).status == 404


def test_the_roles_a_playbook_loads_are_listed_and_changed_only_safely(tmp_path: Path) -> None:
    from antsible.activity        import ActivityLog
    from antsible.auth.identity   import Identity
    from antsible.config.watcher  import ConfigWatcher
    from antsible.routes.orgs     import OrgRoutes
    from antsible.routes.projects import ProjectRoutes
    from test_config      import write as write_file
    from test_routes_orgs import FakeAuth
    folder = tmp_path / "site"
    for name, text in {"site.yml": "- hosts: all\n  roles: [web, community.general.thing]\n",
                       "other.yml": "- hosts: db\n  tasks:\n    - include_role: { name: web }\n",
                       "roles/web/tasks/main.yml": "- debug: { msg: hi }\n",
                       "roles/web/templates/site.conf.j2": "listen {{ port }}\n",
                       "roles/web/meta/main.yml": "dependencies: [common]\n",
                       "roles/common/tasks/main.yml": "- ping:\n"}.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text)
    (folder / "roles/web/files").mkdir()
    (folder / "roles/web/files/tool.bin").write_bytes(b"\x7fELF\0\0")
    (folder / "roles/web/tasks/main.yml").chmod(0o755)
    (tmp_path / "secret").write_text("secret")
    (folder / "roles/web/files/secret").symlink_to(tmp_path / "secret")
    root = tmp_path / "antsible.d"
    write_file(root, "orgs/web/org.yml", "name: Web\nmembers: [pam:root, pam:sam]\ngrants:\n"
                                         "  - { to: pam:root, can: admin, on: all }\n"
                                         "  - { to: pam:sam, can: run, on: all }\n")
    write_file(root, "orgs/web/projects/site/project.yml",
               f"name: Site\nrepository: {{ path: {folder} }}\n")
    orgs   = OrgRoutes(ConfigWatcher(root), ActivityLog(tmp_path / "activity"), FakeAuth())
    routes = ProjectRoutes(orgs, ProjectFiles(tmp_path / "state"))
    admin, sam = Identity("pam", "root"), Identity("pam", "sam")
    roles = routes.playbook(admin, "web", "site", "main", "site.yml").body["roles"]
    assert [(role["name"], role["path"], role["used_by"]) for role in roles] == [
        ("web", "roles/web", 2), ("common", "roles/common", 2),
        ("community.general.thing", None, 0)]
    web = {item["path"]: item["editable"] for item in roles[0]["files"]}
    assert web == {"roles/web/files/tool.bin": False, "roles/web/meta/main.yml": True,
                   "roles/web/tasks/main.yml": True,
                   "roles/web/templates/site.conf.j2": True}
    ask = {"org": "web", "project": "site", "repository": "main", "path": "site.yml",
           "file": "roles/web/tasks/main.yml"}
    shown = routes.role_file(admin, "web", "site", "main", "site.yml", ask["file"]).body
    assert shown["text"] == "- debug: { msg: hi }\n" and shown["writable"]
    as_sam = routes.role_file(sam, "web", "site", "main", "site.yml", ask["file"]).body
    assert not as_sam["writable"]
    assert routes.save_role_file(sam, None, {**ask, "text": "x", "base": shown["base"]}).status \
        == 409
    bad = routes.check_role_file(admin, None, {**ask, "text": "- [unclosed\n"}).body
    assert "not valid YAML" in bad["problems"][0]["message"]
    saved = routes.save_role_file(admin, None, {**ask, "text": "- ping:\n", "base": shown["base"]})
    assert saved.body == {"saved": True}
    assert (folder / ask["file"]).read_text() == "- ping:\n"
    assert (folder / ask["file"]).stat().st_mode & 0o111 == 0
    stale = routes.save_role_file(admin, None, {**ask, "text": "- x:\n", "base": shown["base"]})
    assert stale.status == 409 and "changed since" in stale.body["error"]
    binary = routes.save_role_file(admin, None, {**ask, "file": "roles/web/files/tool.bin",
                                                 "text": "x", "base": ""})
    assert binary.status == 409
    # Only a file a loaded role's listing gives: never one elsewhere, nor through a link.
    for wanted in ("roles/web/files/secret", "../secret", "site.yml", "roles/other/x.yml"):
        assert routes.role_file(admin, "web", "site", "main", "site.yml", wanted).status == 404
        assert routes.save_role_file(admin, None, {**ask, "file": wanted, "text": "x",
                                                   "base": ""}).status == 404
