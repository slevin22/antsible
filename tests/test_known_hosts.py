"""Each organization's SSH host keys: recorded once, listed with fingerprints, and forgotten only
by its administrators when a key changed for a good reason."""

# =============================================================================
# Imports
# =============================================================================

import base64
import hashlib

from http    import HTTPStatus
from pathlib import Path
from typing  import Any

import pytest

from antsible.activity           import ActivityLog
from antsible.auth.identity      import Identity
from antsible.config.watcher     import ConfigWatcher
from antsible.known_hosts        import KnownHosts, changed_key, fingerprint
from antsible.routes.known_hosts import KnownHostRoutes
from antsible.routes.orgs        import OrgRoutes

from test_config      import write
from test_routes_orgs import FakeAuth


# =============================================================================
# Constants
# =============================================================================

KEY = base64.b64encode(b"\x00\x00\x00\x0bssh-ed25519" + bytes(range(32))).decode()
OTHER = base64.b64encode(b"\x00\x00\x00\x0bssh-ed25519" + bytes(range(1, 33))).decode()
ORG = """\
name: Lab
members: [pam:root, pam:sam]
grants:
  - to: pam:root
    can: admin
    on: all
  - to: pam:sam
    can: run
    on: all
"""
ROOT = Identity("pam", "root")
SAM  = Identity("pam", "sam")


# =============================================================================
# Tests
# =============================================================================

def test_runs_record_new_keys_and_refuse_changed_ones(tmp_path: Path) -> None:
    known   = KnownHosts(tmp_path / "state")
    private = tmp_path / "private"
    private.mkdir()
    copy    = known.copy_for("lab", private)
    options = known.ssh_options(copy)
    assert f"UserKnownHostsFile={copy}" in options and copy.parent == private
    assert "StrictHostKeyChecking=accept-new" in options and "HashKnownHosts=no" in options
    assert known.file("lab").stat().st_mode & 0o777 == 0o600
    assert copy.stat().st_mode & 0o777 == 0o600
    assert changed_key("@@@ WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED! @@@")
    assert changed_key("Host key verification failed.") and not changed_key("Connection refused")


def test_a_run_adds_new_host_keys_and_changes_nothing_recorded(tmp_path: Path) -> None:
    known   = KnownHosts(tmp_path / "state")
    known.file("lab").write_text(f"mars.oak.home ssh-ed25519 {KEY}\n")
    private = tmp_path / "private"
    private.mkdir()
    copy    = known.copy_for("lab", private)
    assert copy.read_text() == f"mars.oak.home ssh-ed25519 {KEY}\n"
    # What a run might leave: a new host, a new key for a recorded host, a recorded host
    # removed, a marker line, options, a name hashed, and text that is no key at all.
    copy.write_text(f"venus.oak.home ssh-ed25519 {KEY}\n"
                    f"mars.oak.home ssh-ed25519 {OTHER}\n"
                    f"@cert-authority * ssh-ed25519 {KEY}\n"
                    f"|1|abc=|def= ssh-ed25519 {KEY}\n"
                    f"pluto.oak.home ssh-ed25519 {KEY} a comment\n"
                    f"name: Other\nmembers: [everyone]\n"
                    f"[fred.oak.home]:2222,10.0.0.9 ssh-ed25519 {KEY}\n")
    assert known.learn("lab", copy) == 2
    assert known.file("lab").read_text() == (f"mars.oak.home ssh-ed25519 {KEY}\n"
                                             f"venus.oak.home ssh-ed25519 {KEY}\n"
                                             f"[fred.oak.home]:2222,10.0.0.9 ssh-ed25519 {KEY}\n")
    assert known.learn("lab", copy) == 0


def test_nothing_is_read_or_written_through_a_link(tmp_path: Path) -> None:
    known  = KnownHosts(tmp_path / "state")
    target = tmp_path / "org.yml"
    target.write_text("name: Other\n")
    folder = known.folder("lab")
    folder.mkdir(parents=True)
    # Left by a run of an older release, which could write in this folder.
    (folder / "known_hosts").symlink_to(target)
    (folder / "known_hosts.tmp").symlink_to(target)
    assert known.entries("lab") == [] and not known.file("lab").is_symlink()
    private = tmp_path / "private"
    private.mkdir()
    (private / "copy").symlink_to(target)
    assert known.learn("lab", private / "copy") == 0
    known.file("lab").write_text(f"mars.oak.home ssh-ed25519 {KEY}\n")
    assert known.forget("lab", "mars.oak.home") == 1
    assert target.read_text() == "name: Other\n"
    (private / "known_hosts").symlink_to(target)
    with pytest.raises(OSError):
        known.copy_for("lab", private)


def test_hosts_are_listed_and_forgotten_by_any_name_or_port(tmp_path: Path) -> None:
    known = KnownHosts(tmp_path / "state")
    known.file("lab").write_text(f"mars.oak.home ssh-ed25519 {KEY}\n"
                                 f"[fred.oak.home]:2222 ssh-ed25519 {KEY}\n"
                                 f"# a comment\n")
    entries = known.entries("lab")
    assert [entry["host"] for entry in entries] == ["fred.oak.home", "mars.oak.home"]
    expected = "SHA256:" + base64.b64encode(
        hashlib.sha256(base64.b64decode(KEY)).digest()).decode().rstrip("=")
    assert entries[0]["fingerprint"] == fingerprint(KEY) == expected
    assert known.forget("lab", "fred.oak.home") == 1
    assert known.forget("lab", "fred.oak.home") == 0
    assert [entry["host"] for entry in known.entries("lab")] == ["mars.oak.home"]
    assert "# a comment" in known.file("lab").read_text()


def test_only_the_organizations_administrators_forget_a_key(tmp_path: Path) -> None:
    root = tmp_path / "antsible.d"
    write(root, "orgs/lab/org.yml", ORG)
    auth: Any = FakeAuth()
    orgs  = OrgRoutes(ConfigWatcher(root), ActivityLog(tmp_path / "activity"), auth)
    known = KnownHosts(tmp_path / "state")
    known.file("lab").write_text(f"mars.oak.home ssh-ed25519 {KEY}\n")
    routes = KnownHostRoutes(orgs, known)
    listed = routes.hosts_of(SAM, "lab").body
    assert [entry["host"] for entry in listed["hosts"]] == ["mars.oak.home"]
    assert not listed["can_forget"]
    asked = {"org": "lab", "host": "mars.oak.home"}
    assert routes.forget(SAM, None, asked).status == HTTPStatus.FORBIDDEN
    assert routes.forget(Identity("pam", "stranger"), None, asked).status == HTTPStatus.NOT_FOUND
    assert routes.forget(ROOT, None, asked).body == {"removed": 1}
    assert known.entries("lab") == []


def test_the_options_reach_a_host_that_sets_its_own_ssh_arguments_and_survive_a_space(
        tmp_path: Path) -> None:
    import shlex
    known   = KnownHosts(tmp_path / "state folder")
    private = tmp_path / "private run"
    private.mkdir()
    copy = known.copy_for("lab", private)
    given = known.ssh_environment(copy)
    # Whichever of the two a host's own variable replaces, the other carries the options.
    assert given["ANSIBLE_SSH_COMMON_ARGS"] == given["ANSIBLE_SSH_EXTRA_ARGS"]
    words = shlex.split(given["ANSIBLE_SSH_COMMON_ARGS"])
    assert f"UserKnownHostsFile={copy}" in words and "StrictHostKeyChecking=accept-new" in words
