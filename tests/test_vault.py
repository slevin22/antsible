"""The vault: sealing, the master key, and each organization's encrypted store."""

# =============================================================================
# Imports
# =============================================================================

import shutil
import sqlite3
import stat

from pathlib import Path

import pytest

from ansible_log_viewer.vault.master  import (CREDENTIAL_NAME, MasterKeyProblem, create_key_file,
                                              load_master_key)
from ansible_log_viewer.vault.sealing import SealBroken, new_key, seal, unseal
from ansible_log_viewer.vault.store   import Vault, VaultClosed


# =============================================================================
# Constants
# =============================================================================

SECRET = "correct-horse-battery-staple-canary"
PLACE  = ("secret", "web-team", "deploy", "1")


# =============================================================================
# Helpers
# =============================================================================

@pytest.fixture
def key_file(tmp_path: Path) -> Path:
    path = tmp_path / "keys" / "master.key"
    create_key_file(path)
    return path


@pytest.fixture
def vault(tmp_path: Path, key_file: Path) -> Vault:
    return Vault(tmp_path / "state", load_master_key(key_file))


# =============================================================================
# Sealing
# =============================================================================

def test_a_sealed_value_opens_only_with_its_key_at_its_place() -> None:
    key    = new_key()
    sealed = seal(key, b"value", PLACE)
    assert unseal(key, sealed, PLACE) == bytearray(b"value")
    with pytest.raises(SealBroken):
        unseal(key, sealed, ("secret", "web-team", "other", "1"))
    with pytest.raises(SealBroken):
        unseal(new_key(), sealed, PLACE)


def test_an_altered_value_does_not_open() -> None:
    key     = new_key()
    sealed  = seal(key, b"value", PLACE)
    flipped = bytes([sealed.ciphertext[0] ^ 1]) + sealed.ciphertext[1:]
    altered = type(sealed)(sealed.key_id, sealed.nonce, flipped)
    with pytest.raises(SealBroken):
        unseal(key, altered, PLACE)


def test_every_seal_uses_a_fresh_nonce() -> None:
    key = new_key()
    assert seal(key, b"same", PLACE).nonce != seal(key, b"same", PLACE).nonce


# =============================================================================
# Master key
# =============================================================================

def test_a_new_key_file_is_private_and_never_overwritten(key_file: Path) -> None:
    assert stat.S_IMODE(key_file.stat().st_mode) == 0o400
    with pytest.raises(FileExistsError):
        create_key_file(key_file)


def test_a_key_file_others_can_read_is_refused(key_file: Path) -> None:
    key_file.chmod(0o644)
    with pytest.raises(MasterKeyProblem, match="every user"):
        load_master_key(key_file)


def test_a_systemd_credential_comes_first(tmp_path: Path, key_file: Path,
                                          monkeypatch: pytest.MonkeyPatch) -> None:
    credentials = tmp_path / "credentials"
    credentials.mkdir()
    shutil.copy(key_file, credentials / CREDENTIAL_NAME)
    monkeypatch.setenv("CREDENTIALS_DIRECTORY", str(credentials))
    master = load_master_key(tmp_path / "missing.key")
    assert master is not None
    assert "systemd credential" in master.source


def test_without_a_key_the_vault_is_closed(tmp_path: Path) -> None:
    vault = Vault(tmp_path, None)
    assert not vault.is_open
    with pytest.raises(VaultClosed):
        vault.of("web-team").put("deploy", "password", {"password": SECRET}, "pam:sam")


# =============================================================================
# Store
# =============================================================================

def test_secrets_are_stored_sealed_and_listed_without_values(vault: Vault, tmp_path: Path) -> None:
    store = vault.of("web-team")
    info  = store.put("deploy", "password", {"username": "deploy", "password": SECRET}, "pam:sam")
    assert (info.version, info.fields) == (1, ("password", "username"))
    assert SECRET not in repr(store.list())

    revealed = store.reveal("deploy")
    assert revealed is not None and revealed["password"] == bytearray(SECRET.encode())
    for path in (tmp_path / "state").rglob("*"):
        if path.is_file():
            assert SECRET.encode() not in path.read_bytes()


def test_replacing_a_secret_leaves_only_the_new_version(vault: Vault) -> None:
    store = vault.of("web-team")
    store.put("deploy", "password", {"password": "old"}, "pam:sam")
    store.put("deploy", "password", {"password": "new"}, "pam:sam")
    assert [info.version for info in store.list()] == [2]
    assert store.reveal("deploy") == {"password": bytearray(b"new")}
    assert store.remove("deploy")
    assert store.reveal("deploy") is None


def test_a_ciphertext_moved_to_another_secret_does_not_open(vault: Vault) -> None:
    store = vault.of("web-team")
    store.put("first", "password", {"password": "one"}, "pam:sam")
    store.put("second", "password", {"password": "two"}, "pam:sam")
    with sqlite3.connect(store.path) as database:
        first = database.execute("select data_nonce, data_key, nonce, ciphertext from secrets "
                                 "where name = 'first'").fetchone()
        database.execute("update secrets set data_nonce = ?, data_key = ?, nonce = ?, "
                         "ciphertext = ? where name = 'second'", first)
    with pytest.raises(SealBroken):
        store.reveal("second")


def test_one_organizations_vault_does_not_open_as_another(vault: Vault) -> None:
    vault.of("web-team").put("deploy", "password", {"password": SECRET}, "pam:sam")
    other = vault.of("data-team")
    other.path.parent.mkdir(parents=True)
    shutil.copy(vault.of("web-team").path, other.path)
    with pytest.raises(SealBroken):
        other.reveal("deploy")


def test_another_master_key_opens_nothing(vault: Vault, tmp_path: Path) -> None:
    vault.of("web-team").put("deploy", "password", {"password": SECRET}, "pam:sam")
    other_key = tmp_path / "other.key"
    create_key_file(other_key)
    with pytest.raises(SealBroken):
        Vault(tmp_path / "state", load_master_key(other_key)).of("web-team").reveal("deploy")


def test_vault_files_are_private(vault: Vault) -> None:
    store = vault.of("web-team")
    store.put("deploy", "password", {"password": SECRET}, "pam:sam")
    assert stat.S_IMODE(store.path.stat().st_mode) == 0o600
    assert stat.S_IMODE(store.path.parent.stat().st_mode) == 0o700
