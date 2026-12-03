"""Linked credential fields: one secret shared by several credentials, so changing it once
changes them all."""

# =============================================================================
# Imports
# =============================================================================

from pathlib import Path

import pytest

from antsible.config.loader import load_config
from antsible.config.model  import Config
from antsible.handoff       import HandoffFailed, linked_secret
from antsible.vault.master  import create_key_file, load_master_key
from antsible.vault.store   import Vault

from test_config import write


# =============================================================================
# Constants
# =============================================================================

CREDENTIALS = """\
credentials:
  database-admin:
    kind: password
  reporting:
    kind: password
    links: { password: database-admin }
  backup:
    kind: become
    links: { password: database-admin.password }
"""

FIRST = {"ssh": "private_key", "password": "password", "become": "password", "vault": "password",
         "token": "token"}


# =============================================================================
# Helpers
# =============================================================================

def load(tmp_path: Path, credentials: str) -> Config:
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", "name: Web\n")
    write(root, "orgs/web/credentials.yml", credentials)
    return load_config(root)


# =============================================================================
# Tests
# =============================================================================

def test_linked_fields_load(tmp_path: Path) -> None:
    config = load(tmp_path, CREDENTIALS)
    assert config.problems == []
    credentials = config.organizations["web"].credentials
    assert credentials["reporting"].links == {"password": ("database-admin", "password")}


@pytest.mark.parametrize(("credentials", "message"), [
    ("credentials:\n  a: { kind: token, links: { password: b } }\n  b: { kind: password }\n",
     "has no field “password”"),
    ("credentials:\n  a: { kind: password, links: { password: nobody } }\n",
     "not another credential"),
    ("credentials:\n  a: { kind: password, links: { password: b.token } }\n"
     "  b: { kind: password }\n",
     "has no field “token”"),
    ("credentials:\n  a: { kind: password, links: { password: b } }\n"
     "  b: { kind: password, links: { password: c } }\n  c: { kind: password }\n",
     "link to the credential they come from"),
])
def test_bad_links_are_reported(tmp_path: Path, credentials: str, message: str) -> None:
    found = [problem.message for problem in load(tmp_path, credentials).problems]
    assert any(message in text for text in found)


def test_a_linked_field_is_read_from_the_credential_it_links_to(tmp_path: Path) -> None:
    credentials = load(tmp_path, CREDENTIALS).organizations["web"].credentials
    create_key_file(tmp_path / "master.key")
    vault = Vault(tmp_path / "state", load_master_key(tmp_path / "master.key")).of("web")
    vault.put("database-admin", "password", {"password": "first", "username": "admin"}, "pam:sam")
    vault.put("reporting", "password", {"password": "unused", "username": "reports"}, "pam:sam")

    reporting = linked_secret(vault, credentials["reporting"], FIRST, credentials)
    assert reporting == {"password": bytearray(b"first"), "username": bytearray(b"reports")}
    assert linked_secret(vault, credentials["backup"], FIRST, credentials) \
        == {"password": bytearray(b"first")}

    vault.put("database-admin", "password", {"password": "rotated"}, "pam:sam")
    assert linked_secret(vault, credentials["backup"], FIRST, credentials)["password"] \
        == bytearray(b"rotated")

    vault.remove("database-admin")
    with pytest.raises(HandoffFailed):
        linked_secret(vault, credentials["backup"], FIRST, credentials)
