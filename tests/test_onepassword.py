"""1Password credentials: read by reference with the organization's own token, never on a command
line, and checked at load."""

# =============================================================================
# Imports
# =============================================================================

import os
import stat

from pathlib import Path

import pytest

from antsible.config.loader import load_config
from antsible.config.model  import Config
from antsible.handoff       import HandoffFailed, outside_reader, secret_of
from antsible.vault.master  import create_key_file, load_master_key
from antsible.vault.store   import Vault

from test_config import write


# =============================================================================
# Constants
# =============================================================================

TOKEN = "ops_canary_token_never_on_a_command_line"

CREDENTIALS = """\
onepassword: { token: op-token }
credentials:
  op-token: { kind: token }
  database: { kind: password, stored: "op://Production/Database/password" }
"""

# A stand-in for 1Password's op command: it answers only with the right token, and notes the
# command line it was given so the test can see the token was not on it.
FAKE_OP = f"""#!/bin/sh
echo "$@" >> "{{log}}"
if [ "$OP_SERVICE_ACCOUNT_TOKEN" != "{TOKEN}" ]; then echo "[ERROR] invalid token" >&2; exit 1; fi
case "$3" in
  op://Production/Database/password) printf 's3cret-from-1password' ;;
  *) echo "[ERROR] could not find item" >&2; exit 1 ;;
esac
"""


# =============================================================================
# Helpers
# =============================================================================

def load(tmp_path: Path, credentials: str = CREDENTIALS) -> Config:
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", "name: Web\n")
    write(root, "orgs/web/credentials.yml", credentials)
    return load_config(root)


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Config, object, Path]:
    tools = tmp_path / "bin"
    tools.mkdir()
    log   = tmp_path / "op-calls.log"
    fake  = tools / "op"
    fake.write_text(FAKE_OP.replace("{log}", str(log)))
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{tools}{os.pathsep}{os.environ['PATH']}")
    config = load(tmp_path)
    create_key_file(tmp_path / "master.key")
    vault = Vault(tmp_path / "state", load_master_key(tmp_path / "master.key")).of("web")
    vault.put("op-token", "token", {"token": TOKEN}, "pam:sam")
    return config, vault, log


# =============================================================================
# Tests
# =============================================================================

def test_a_credential_kept_in_1password_is_read_with_the_organizations_token(setup) -> None:
    config, vault, log = setup
    assert config.problems == []
    credentials = config.organizations["web"].credentials
    read, forget = outside_reader(vault, credentials)
    secret = secret_of(vault, credentials["database"], "password", read)
    forget()
    assert secret == {"password": bytearray(b"s3cret-from-1password")}
    assert TOKEN not in log.read_text()
    assert "op://Production/Database/password" in log.read_text()


def test_unknown_items_and_missing_setup_say_why(setup, tmp_path: Path) -> None:
    config, vault, _ = setup
    credentials = config.organizations["web"].credentials
    read, _ = outside_reader(vault, credentials)
    with pytest.raises(HandoffFailed, match="could not find item"):
        read("op://Production/Missing/password")
    with pytest.raises(HandoffFailed, match="not a 1Password reference"):
        read("op:// bad")
    with pytest.raises(HandoffFailed, match="names no credential holding"):
        secret_of(vault, credentials["database"], "password", None)


def test_the_token_credential_must_be_a_vault_token(tmp_path: Path) -> None:
    found = [problem.message for problem in load(
        tmp_path, CREDENTIALS.replace("op-token: { kind: token }",
                               "op-token: { kind: token, stored: \"op://x/y/z\" }")).problems]
    assert any("1Password token should be a token kept in the vault" in text for text in found)
    missing = [problem.message for problem in load(tmp_path, "onepassword: { token: nope }\n"
                                                             "credentials: {}\n").problems]
    assert any("no credential “nope”" in text for text in missing)
