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
    options = known.ssh_options("lab")
    assert f"UserKnownHostsFile={known.file('lab')}" in options
    assert "StrictHostKeyChecking=accept-new" in options and "HashKnownHosts=no" in options
    assert known.file("lab").stat().st_mode & 0o777 == 0o600
    assert changed_key("@@@ WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED! @@@")
    assert changed_key("Host key verification failed.") and not changed_key("Connection refused")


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
