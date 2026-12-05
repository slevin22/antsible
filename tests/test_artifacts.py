"""The artifact store: files left by runs, versioned uploads, and the lookup runs use."""

# =============================================================================
# Imports
# =============================================================================

import hashlib
import io
import os
import shutil
import subprocess

from pathlib import Path

import pytest

import antsible.artifacts as artifacts_module

from antsible.artifacts import (RUN_FILES, ArtifactProblem, ArtifactStore,
                                version_key)
from antsible.running   import LOOKUP_DIR


# =============================================================================
# Tests
# =============================================================================

def test_a_run_keeps_plain_files_with_checksums(tmp_path: Path) -> None:
    left = tmp_path / "left"
    (left / "reports").mkdir(parents=True)
    (left / "reports" / "disk.txt").write_text("sda 40%\n")
    (left / "secret-link").symlink_to("/etc/passwd")
    (left / ".hidden").write_text("x")
    store = ArtifactStore(tmp_path / "state")
    kept = store.keep_run("web", "run-1", left)
    assert [item["name"] for item in kept] == ["reports/disk.txt"]
    assert kept[0]["sha256"] == hashlib.sha256(b"sda 40%\n").hexdigest()
    listed = store.run_files("web", "run-1")
    assert any("secret-link" in item for item in listed["skipped"])
    assert store.run_file("web", "run-1", "reports/disk.txt").read_text() == "sda 40%\n"
    assert store.run_file("web", "run-1", "../../etc/passwd") is None
    store.forget_run("web", "run-1")
    assert store.run_files("web", "run-1")["files"] == []


def test_a_run_keeps_no_more_than_its_limit(tmp_path: Path) -> None:
    left = tmp_path / "left"
    left.mkdir()
    for number in range(RUN_FILES + 5):
        (left / f"file-{number:03d}.txt").write_text("x")
    kept = ArtifactStore(tmp_path / "state").keep_run("web", "run-2", left)
    assert len(kept) == RUN_FILES


def test_uploads_are_versioned_and_never_overwritten(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path / "state")
    for version in ("1.9.0", "1.10.0", "1.2.0"):
        data = f"installer {version}".encode()
        store.save("web", "site", "installer", version, "setup.sh", io.BytesIO(data), len(data),
                   "pam:sam")
    with pytest.raises(ArtifactProblem, match="already kept"):
        store.save("web", "site", "installer", "1.2.0", "setup.sh", io.BytesIO(b"x"), 1, "pam:sam")
    listed = store.library("web", "site")
    assert [item["version"] for item in listed[0]["versions"]] == ["1.10.0", "1.9.0", "1.2.0"]
    path, meta = store.file_of("web", "site", "installer", "1.9.0")
    assert path.read_bytes() == b"installer 1.9.0" and meta["file"] == "setup.sh"
    assert store.delete("web", "site", "installer", "1.9.0")
    assert store.file_of("web", "site", "installer", "1.9.0") is None


@pytest.mark.parametrize(("name", "version", "message"), [
    ("../escape", "1.0", "A name is"), ("ok", "1.0/../x", "A version is"), ("ok", "", "A version"),
    # A trailing newline once passed the checks, whose $ allows one.
    ("ok\n", "1.0", "A name is"), ("ok", "1.0\n", "A version is"),
])
def test_bad_names_are_refused(tmp_path: Path, name: str, version: str, message: str) -> None:
    with pytest.raises(ArtifactProblem, match=message):
        ArtifactStore(tmp_path).save("web", "site", name, version, "f", io.BytesIO(b"x"), 1, "x")


def test_an_organization_keeps_files_up_to_its_limit(tmp_path: Path,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(artifacts_module, "ORG_LIMIT", 10)
    store = ArtifactStore(tmp_path / "state")
    store.save("web", "site", "a", "1", "a", io.BytesIO(b"123456"), 6, "pam:sam")
    with pytest.raises(ArtifactProblem, match="would pass"):
        store.save("web", "other", "b", "1", "b", io.BytesIO(b"12345"), 5, "pam:sam")
    store.save("other-org", "site", "b", "1", "b", io.BytesIO(b"12345"), 5, "pam:sam")
    assert store.library_size("web") == 6


def test_a_nearly_full_disk_keeps_no_upload(tmp_path: Path,
                                            monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(artifacts_module, "KEEP_FREE", 1 << 62)
    with pytest.raises(ArtifactProblem, match="nearly full"):
        ArtifactStore(tmp_path / "state").save("web", "site", "a", "1", "a", io.BytesIO(b"1"), 1,
                                               "pam:sam")


def test_a_short_upload_leaves_nothing(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path / "state")
    with pytest.raises(ArtifactProblem, match="stopped"):
        store.save("web", "site", "big", "1.0", "big.bin", io.BytesIO(b"abc"), 10, "pam:sam")
    assert store.library("web", "site") == []


def test_versions_sort_as_people_expect() -> None:
    assert sorted(["1.10", "1.9", "1.2.1", "2.0-rc1"], key=version_key) == \
        ["1.2.1", "1.9", "1.10", "2.0-rc1"]


def test_a_playbook_finds_artifacts_by_name_and_version(tmp_path: Path) -> None:
    program = shutil.which("ansible-playbook")
    if program is None:
        pytest.skip("ansible-playbook is not installed")
    store = ArtifactStore(tmp_path / "state")
    for version in ("1.0", "1.1"):
        data = f"v{version}".encode()
        store.save("web", "site", "bundle", version, "bundle.txt", io.BytesIO(data), len(data), "x")
    playbook = tmp_path / "play.yml"
    playbook.write_text("""\
- hosts: localhost
  gather_facts: false
  tasks:
    - ansible.builtin.copy:
        content: "{{ newest }} {{ older }}"
        dest: "{{ lookup('env', 'OUT') }}"
      vars:
        newest: "{{ lookup('file', lookup('antsible_artifact', 'bundle')) }}"
        older: "{{ lookup('file', lookup('antsible_artifact', 'bundle', version='1.0')) }}"
""")
    out = tmp_path / "out.txt"
    left = tmp_path / "left"
    left.mkdir()
    env = {**os.environ, "ANSIBLE_LOOKUP_PLUGINS": str(LOOKUP_DIR), "OUT": str(out),
           "ANTSIBLE_ARTIFACTS": str(left),
           "ANTSIBLE_ARTIFACT_LIBRARY": str(store.library_folder("web", "site")),
           "ANSIBLE_LOCALHOST_WARNING": "False", "HOME": str(tmp_path),
           "ANSIBLE_LOCAL_TEMP": str(tmp_path / "tmp")}
    done = subprocess.run([program, "-i", "localhost,", "-c", "local", str(playbook)], env=env,
                          capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    assert out.read_text() == "v1.1 v1.0"
    # What it read is noted for the server, never kept as a file the run left.
    assert store.keep_run("web", "run-1", left) == []
    store.note_run_reads("web", "site", "deploy", left)
    versions = {item["version"]: item for item in store.library("web", "site")[0]["versions"]}
    assert versions["1.0"]["read_by"] == versions["1.1"]["read_by"] == ["deploy"]
    assert versions["1.0"]["last_read"]


def test_a_version_says_when_it_was_last_read_and_which_templates_use_it(tmp_path: Path) -> None:
    from typing import Any

    from antsible.activity         import ActivityLog
    from antsible.auth.identity    import Identity
    from antsible.config.watcher   import ConfigWatcher
    from antsible.projects         import ProjectFiles
    from antsible.routes.artifacts import ArtifactRoutes
    from antsible.routes.orgs      import OrgRoutes

    from test_config      import write
    from test_routes_orgs import FakeAuth

    folder = tmp_path / "site"
    folder.mkdir()
    (folder / "newest.yml").write_text("- hosts: all\n  tasks:\n    - copy:\n        src: "
                                       "\"{{ lookup('antsible_artifact', 'tool') }}\"\n")
    (folder / "pinned.yml").write_text("- hosts: all\n  vars:\n    x: \"{{ lookup("
                                       "\"antsible_artifact\", \"tool\", version=\"1.0\") }}\"\n")
    (folder / "none.yml").write_text("- hosts: all\n")
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", "name: Web\nmembers: [pam:ed]\ngrants:\n"
          "  - { to: pam:ed, can: edit, on: all }\n")
    write(root, "orgs/web/projects/site/project.yml",
          f"name: Site\nrepository: {{ path: {folder} }}\n")
    for slug, book in (("newest", "newest.yml"), ("pinned", "pinned.yml"), ("ran", "none.yml")):
        write(root, f"orgs/web/projects/site/templates/{slug}.yml",
              f"name: {slug.title()}\nplaybook: {book}\ninventory: lab\n")
    write(root, "orgs/web/inventories/lab/inventory.yml", "name: Lab\n")
    auth: Any = FakeAuth()
    orgs   = OrgRoutes(ConfigWatcher(root), ActivityLog(tmp_path / "state"), auth)
    store  = ArtifactStore(tmp_path / "state")
    routes = ArtifactRoutes(orgs, store, ProjectFiles(tmp_path / "files"))
    for version in ("1.0", "1.1"):
        store.save("web", "site", "tool", version, "tool.sh", io.BytesIO(b"x"), 1, "ed")
    store.note_read("web", "site", [("tool", "1.0"), ("gone", "9")], "ran")

    def versions() -> dict[str, Any]:
        listed = routes.artifacts_of(Identity("pam", "ed"), "web").body["projects"][0]
        return {item["version"]: item for item in listed["artifacts"][0]["versions"]}
    shown = versions()
    assert [(user["slug"], user["how"]) for user in shown["1.0"]["used_by"]] == \
        [("pinned", "playbook"), ("ran", "run")]
    assert [user["slug"] for user in shown["1.1"]["used_by"]] == ["newest"]
    assert shown["1.0"]["last_read"] and shown["1.1"]["last_read"] is None
    assert routes.file(Identity("pam", "ed"), "web", "site", "tool", "1.1") is not None
    assert versions()["1.1"]["last_read"]
    # Removing a version forgets what was known of its reads.
    assert store.delete("web", "site", "tool", "1.0")
    assert "tool@1.0" not in store._usage("web", "site")


def test_only_editors_upload_and_viewers_download(tmp_path: Path) -> None:
    from typing import Any

    from antsible.activity         import ActivityLog
    from antsible.routes.artifacts import ArtifactRoutes
    from antsible.auth.identity    import Identity
    from antsible.config.watcher   import ConfigWatcher
    from antsible.routes.orgs      import OrgRoutes

    from test_config     import write
    from test_routes_orgs import FakeAuth

    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", "name: Web\nmembers: [pam:ed, pam:viv]\ngrants:\n"
          "  - { to: pam:ed, can: edit, on: all }\n  - { to: pam:viv, can: view, on: all }\n")
    write(root, "orgs/web/projects/site/project.yml", "name: Site\nrepository: { path: /srv }\n")
    auth: Any = FakeAuth()
    orgs = OrgRoutes(ConfigWatcher(root), ActivityLog(tmp_path / "state"), auth)
    routes = ArtifactRoutes(orgs, ArtifactStore(tmp_path / "state"))
    query = {"org": "web", "project": "site", "name": "tool", "version": "1.0", "file": "tool.sh"}
    refused = routes.upload(Identity("pam", "viv"), query, io.BytesIO(b"x"), 1)
    assert refused.status == 404
    kept = routes.upload(Identity("pam", "ed"), query, io.BytesIO(b"echo\n"), 5)
    assert kept.status == 201 and kept.body["sha256"] == hashlib.sha256(b"echo\n").hexdigest()
    found = routes.file(Identity("pam", "viv"), "web", "site", "tool", "1.0")
    assert found is not None and found[0].read_bytes() == b"echo\n"
    assert routes.file(Identity("pam", "stranger"), "web", "site", "tool", "1.0") is None
    listed = routes.artifacts_of(Identity("pam", "viv"), "web").body["projects"]
    assert listed[0]["artifacts"][0]["name"] == "tool" and not listed[0]["can_upload"]


def test_folders_reached_through_links_are_not_kept(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("not for the run")
    left = tmp_path / "left"
    left.mkdir()
    (left / "linked").symlink_to(outside, target_is_directory=True)
    (left / "fine.txt").write_text("ok")
    kept = ArtifactStore(tmp_path / "state").keep_run("web", "run-3", left)
    assert [item["name"] for item in kept] == ["fine.txt"]


def test_shredding_removes_a_link_without_touching_its_target(tmp_path: Path) -> None:
    from antsible.handoff import shred

    target = tmp_path / "vault.db"
    target.write_text("precious")
    link = tmp_path / "vars.yml"
    link.symlink_to(target)
    shred(link)
    assert not link.exists() and target.read_text() == "precious"


def test_reserved_names_are_not_used_for_uploads(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path / "state")
    meta = store.save("web", "site", "tool", "1.0", "meta.json", io.BytesIO(b"x"), 1, "x")
    assert meta["file"] == "tool.bin"
    assert store.file_of("web", "site", "tool", "1.0")[0].read_bytes() == b"x"


def test_public_artifacts_download_by_their_link_alone(tmp_path: Path) -> None:
    from typing import Any

    from antsible.activity         import ActivityLog
    from antsible.artifacts        import PUBLIC
    from antsible.auth.identity    import Identity
    from antsible.config.watcher   import ConfigWatcher
    from antsible.routes.artifacts import ArtifactRoutes
    from antsible.routes.orgs      import OrgRoutes

    from test_config      import write
    from test_routes_orgs import FakeAuth

    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", "name: Web\nmembers: [pam:ed, pam:viv, pam:pat]\ngrants:\n"
          "  - { to: pam:ed, can: edit, on: all }\n  - { to: pam:viv, can: view, on: all }\n"
          "  - { to: pam:pat, can: edit, on: 'project:Site' }\n")
    write(root, "orgs/web/projects/site/project.yml", "name: Site\nrepository: { path: /srv }\n")
    auth: Any = FakeAuth()
    orgs   = OrgRoutes(ConfigWatcher(root), ActivityLog(tmp_path / "state"), auth)
    store  = ArtifactStore(tmp_path / "state")
    routes = ArtifactRoutes(orgs, store)
    query  = {"org": "web", "project": PUBLIC, "name": "agent", "version": "2.0",
              "file": "agent.tar.gz"}
    # Changing them takes the action on the whole organization, not on one project.
    assert routes.upload(Identity("pam", "viv"), query, io.BytesIO(b"x"), 1).status == 404
    assert routes.upload(Identity("pam", "pat"), query, io.BytesIO(b"x"), 1).status == 404
    kept = routes.upload(Identity("pam", "ed"), query, io.BytesIO(b"tarball"), 7)
    assert kept.status == 201
    link = kept.body["link"]
    listed = routes.artifacts_of(Identity("pam", "viv"), "web").body["public"]
    assert listed["artifacts"][0]["versions"][0]["link"] == link and not listed["can_upload"]
    assert routes.file(Identity("pam", "viv"), "web", PUBLIC, "agent", "2.0") is not None
    found = routes.shared(link)
    assert found is not None and found[0].read_bytes() == b"tarball" and found[1] == "agent.tar.gz"
    assert store.library("web", PUBLIC)[0]["versions"][0]["last_read"]
    assert store.library_size("web") == 7
    # A project's versions have no link, and nothing else opens with a made-up one.
    store.save("web", "site", "tool", "1.0", "tool.sh", io.BytesIO(b"x"), 1, "ed")
    assert "link" not in store.library("web", "site")[0]["versions"][0]
    assert routes.shared("x" * 32) is None and routes.shared("../../etc/passwd") is None
    # A new link: the old one stops working at once.
    assert routes.new_link(Identity("pam", "viv"), None,
                           {"org": "web", "name": "agent", "version": "2.0"}).status == 404
    fresh = routes.new_link(Identity("pam", "ed"), None,
                            {"org": "web", "name": "agent", "version": "2.0"}).body["link"]
    assert fresh != link and routes.shared(link) is None and routes.shared(fresh) is not None
    removed = routes.delete(Identity("pam", "ed"), None, {"org": "web", "project": PUBLIC,
                                                          "name": "agent", "version": "2.0"})
    assert removed.status == 200
    assert routes.shared(fresh) is None


def test_a_project_version_is_copied_to_the_public_artifacts(tmp_path: Path) -> None:
    from typing import Any

    from antsible.activity         import ActivityLog
    from antsible.artifacts        import PUBLIC
    from antsible.auth.identity    import Identity
    from antsible.config.watcher   import ConfigWatcher
    from antsible.routes.artifacts import ArtifactRoutes
    from antsible.routes.orgs      import OrgRoutes

    from test_config      import write
    from test_routes_orgs import FakeAuth

    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", "name: Web\nmembers: [pam:ed, pam:viv, pam:pat]\ngrants:\n"
          "  - { to: pam:ed, can: edit, on: all }\n  - { to: pam:viv, can: view, on: all }\n"
          "  - { to: pam:pat, can: edit, on: 'project:Site' }\n")
    write(root, "orgs/web/projects/site/project.yml", "name: Site\nrepository: { path: /srv }\n")
    auth: Any = FakeAuth()
    orgs   = OrgRoutes(ConfigWatcher(root), ActivityLog(tmp_path / "state"), auth)
    store  = ArtifactStore(tmp_path / "state")
    routes = ArtifactRoutes(orgs, store)
    store.save("web", "site", "installer", "1.0", "setup.sh", io.BytesIO(b"echo\n"), 5, "ed")
    body = {"org": "web", "project": "site", "name": "installer", "version": "1.0"}
    # Public changes need upload on the whole organization: a project editor or viewer cannot.
    assert routes.make_public(Identity("pam", "viv"), None, body).status == 404
    assert routes.make_public(Identity("pam", "pat"), None, body).status == 404
    assert routes.make_public(Identity("pam", "ed"), None, {**body, "name": "none"}).status == 404
    made = routes.make_public(Identity("pam", "ed"), None, body)
    assert made.status == 201 and made.body["link"]
    assert made.body["sha256"] == hashlib.sha256(b"echo\n").hexdigest()
    found = routes.shared(made.body["link"])
    assert found is not None and found[0].read_bytes() == b"echo\n" and found[1] == "setup.sh"
    assert store.file_of("web", "site", "installer", "1.0") is not None
    # The same public name and version cannot be taken twice; another name can.
    again = routes.make_public(Identity("pam", "ed"), None, body)
    assert again.status == 422 and "already kept" in again.body["error"]
    other = routes.make_public(Identity("pam", "ed"), None, {**body, "public_name": "agent"})
    assert other.status == 201 and other.body["name"] == "agent"
    assert routes.make_public(Identity("pam", "ed"), None,
                              {**body, "public_name": "bad name"}).status == 422
    assert [item["name"] for item in store.library("web", PUBLIC)] == ["agent", "installer"]
    # Copies of public versions are not a thing: only a project's version is copied.
    in_public = {**body, "project": PUBLIC}
    assert routes.make_public(Identity("pam", "ed"), None, in_public).status == 404
