"""1Password credentials: read by reference with the organization's own token, never on a command
line, and checked at load."""

# =============================================================================
# Imports
# =============================================================================

import json
import os
import stat

from pathlib import Path

import pytest

from antsible.config.loader import load_config
from antsible.config.model  import Config, Credential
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


def test_names_with_spaces_and_ssh_keys_in_openssh_form() -> None:
    from antsible.config.kinds     import CREDENTIAL
    from antsible.secret_managers  import REFERENCE
    reference = "op://Homelab/ansible-homelab-key/private key"
    assert REFERENCE.match(reference) and not CREDENTIAL.fields["stored"].check(reference, ())
    assert not REFERENCE.match("op://Homelab/key/private key\nmore")
    asked: list[str] = []
    credential = Credential(name="key", kind="ssh", description="", stored=reference, file="",
                            line=1)
    secret_of(None, credential, "private_key", lambda ref: asked.append(ref) or bytearray(b"k"))
    secret_of(None, credential, "password", lambda ref: asked.append(ref) or bytearray(b"k"))
    # An SSH key's private key is asked for in OpenSSH's form, which ssh-add always reads.
    assert asked == [f"{reference}?ssh-format=openssh", reference]


def test_the_token_credential_must_be_a_vault_token(tmp_path: Path) -> None:
    found = [problem.message for problem in load(
        tmp_path, CREDENTIALS.replace("op-token: { kind: token }",
                               "op-token: { kind: token, stored: \"op://x/y/z\" }")).problems]
    assert any("1Password token should be a token kept in the vault" in text for text in found)
    missing = [problem.message for problem in load(tmp_path, "onepassword: { token: nope }\n"
                                                             "credentials: {}\n").problems]
    assert any("no credential “nope”" in text for text in missing)


def test_the_token_credential_may_be_in_credentials_d(tmp_path: Path) -> None:
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", "name: Web\n")
    write(root, "orgs/web/credentials.yml", "onepassword:\n  token: onepassword-token\n")
    write(root, "orgs/web/credentials.d/onepassword-token.yml", "kind: token\n")
    config = load_config(root)
    assert config.problems == []
    assert config.organizations["web"].credentials["onepassword-token"].manages == "onepassword"


# A stand-in op that also lists, as 1Password's does in JSON: vaults, a vault's items, and an
# item with its fields and their values (which Antsible must drop).
VAULTS = json.dumps([{"id": "v1", "name": "Production"}, {"id": "v2", "name": "Lab"}])
ITEMS  = json.dumps([{"id": "i1", "title": "Database"}])
ITEM   = json.dumps({"fields": [
    {"id": "username", "label": "username", "type": "STRING", "value": "dbadmin"},
    {"id": "p", "label": "password", "type": "CONCEALED", "value": "s3cret-from-1password",
     "section": {"id": "s", "label": "Admin"}}]})
BROWSING_OP = f"""#!/bin/sh
echo "$@" >> "{{log}}"
if [ "$OP_SERVICE_ACCOUNT_TOKEN" != "{TOKEN}" ]; then echo "[ERROR] invalid token" >&2; exit 1; fi
case "$1 $2" in
  "vault list") printf '%s' '{VAULTS}' ;;
  "item list")  printf '%s' '{ITEMS}' ;;
  "item get")   printf '%s' '{ITEM}' ;;
  *) echo "[ERROR] unknown command" >&2; exit 1 ;;
esac
"""


def test_browsing_lists_names_and_never_values(tmp_path: Path,
                                               monkeypatch: pytest.MonkeyPatch) -> None:
    from antsible.secret_managers import ManagerFailed, OnePassword
    tools = tmp_path / "bin"
    tools.mkdir()
    log   = tmp_path / "op-calls.log"
    fake  = tools / "op"
    fake.write_text(BROWSING_OP.replace("{log}", str(log)))
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{tools}{os.pathsep}{os.environ['PATH']}")
    manager = OnePassword(bytearray(TOKEN.encode()))
    assert manager.vaults() == ["Lab", "Production"]
    assert manager.items("Production") == ["Database"]
    fields = manager.fields("Production", "Database")
    assert fields == [{"label": "username", "section": "", "type": "string"},
                      {"label": "password", "section": "Admin", "type": "concealed"}]
    assert "s3cret" not in repr(fields) and "dbadmin" not in repr(fields)
    with pytest.raises(ManagerFailed, match="do not start with a dash"):
        manager.items("--help")
    assert TOKEN not in log.read_text()
    with pytest.raises(ManagerFailed, match="invalid token"):
        OnePassword(bytearray(b"wrong")).vaults()


# The server's switch for 1Password (instance.yml, integrations): on unless switched off, and
# off, nothing asks op.

def test_1password_is_offered_unless_instance_yml_switches_it_off(tmp_path: Path) -> None:
    assert load(tmp_path).instance.offers("onepassword")
    write(tmp_path / "antsible.d", "instance.yml", "integrations: { onepassword: false }\n")
    config = load(tmp_path)
    assert config.problems == []
    assert not config.instance.offers("onepassword")
    # Nothing about the organization's 1Password setup is lost while it is off.
    assert config.organizations["web"].credentials["op-token"].manages == "onepassword"


def test_switched_off_a_runs_1password_secret_is_refused_without_asking_op(setup,
                                                                          tmp_path: Path) -> None:
    from antsible.handoff import hand_over
    config, vault, log = setup
    credentials = config.organizations["web"].credentials
    read, _ = outside_reader(vault, credentials, offered=False)
    with pytest.raises(HandoffFailed, match=r"1Password is switched off on this server \(Server "
                                            r"settings, Secret integrations\)"):
        secret_of(vault, credentials["database"], "password", read)
    folder = tmp_path / "run"
    folder.mkdir(mode=0o700)
    with pytest.raises(HandoffFailed, match="switched off"):
        hand_over(folder, vault, [credentials["database"]], {}, {}, credentials,
                  onepassword=False)
    assert not log.exists()


def test_switched_off_browsing_1password_is_refused(tmp_path: Path) -> None:
    from http import HTTPStatus
    from typing import Any
    from antsible.activity           import ActivityLog
    from antsible.auth.identity      import Identity
    from antsible.config.watcher     import ConfigWatcher
    from antsible.routes.credentials import CredentialRoutes
    from antsible.routes.orgs        import OrgRoutes
    from test_routes_orgs            import FakeAuth
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", "name: Web\nmembers: [pam:sam]\n"
                                    "grants: [{ to: pam:sam, can: admin, on: all }]\n")
    write(root, "orgs/web/credentials.yml", CREDENTIALS)
    write(root, "instance.yml", "integrations:\n  onepassword: false\n")
    auth: Any = FakeAuth()
    create_key_file(tmp_path / "master.key")
    vault = Vault(tmp_path / "state", load_master_key(tmp_path / "master.key"))
    orgs  = OrgRoutes(ConfigWatcher(root), ActivityLog(tmp_path / "state"), auth)
    routes = CredentialRoutes(orgs, vault)
    reply = routes.browse_onepassword(Identity("pam", "sam"), 1.0, {"org": "web", "token": "x"})
    assert reply.status == HTTPStatus.CONFLICT
    assert "switched off" in reply.body["error"]
    listed = routes.credentials_of(Identity("pam", "sam"), "web").body["onepassword"]
    assert listed["offered"] is False and listed["used"] is True
    # The integrations are for the server's administrators only.
    assert routes.integrations(Identity("pam", "sam")).status == HTTPStatus.FORBIDDEN
    found = routes.integrations(Identity("pam", "root")).body
    assert found["integrations"][0]["offered"] is False
    assert [item["slug"] for item in found["integrations"][0]["organizations"]] == ["web"]
