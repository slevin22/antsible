"""Finding the master key, which seals each organization's key.

Looked for in order (docs/SECURITY.md 2.2):

1. A systemd credential named ``antsible-master-key``, in ``$CREDENTIALS_DIRECTORY``. Encrypted
   at rest with ``systemd-creds`` and hidden from other users; its decrypted copy is readable by
   the service's own user, so by runs too until they are separated (docs/SECURITY.md 5).
2. A key file, by default ``/etc/antsible/master.key``. Refused if anyone but its owner and group
   could read it.

Without either, the vault is closed: nothing can be stored or used, and the Keys page says how to
make a key. The key is read once, at start, and only the vault ever sees it.
"""

# =============================================================================
# Imports
# =============================================================================

import os
import stat

from dataclasses import dataclass
from pathlib     import Path

from ansible_log_viewer.vault.sealing import KEY_BYTES, key_id, new_key, wipe


# =============================================================================
# Constants
# =============================================================================

CREDENTIAL_NAME  = "antsible-master-key"
CREDENTIALS_DIR  = "CREDENTIALS_DIRECTORY"
DEFAULT_KEY_FILE = Path("/etc/antsible/master.key")
HEX_LENGTH       = KEY_BYTES * 2
OTHERS_MAY_READ  = stat.S_IROTH | stat.S_IWOTH | stat.S_IXOTH
KEY_FILE_MODE    = 0o400


# =============================================================================
# Types
# =============================================================================

class MasterKeyProblem(Exception):
    """A master key was found but cannot be used. The message says why, without the key."""


@dataclass(frozen=True)
class MasterKey:
    """The master key, where it came from, and its public id."""

    key   : bytearray
    source: str
    id    : str


# =============================================================================
# Helpers
# =============================================================================

def _parse(data: bytes, where: str) -> bytearray:
    """A key file holds the key as 64 hex characters, or as 32 raw bytes."""
    text = data.strip()
    try:
        if len(text) == HEX_LENGTH:
            return bytearray(bytes.fromhex(text.decode("ascii")))
    except (UnicodeDecodeError, ValueError):
        pass
    if len(data) == KEY_BYTES:
        return bytearray(data)
    raise MasterKeyProblem(f"{where} does not hold a 32-byte key (64 hex characters).")


def _read(path: Path, where: str, check_mode: bool) -> MasterKey:
    if check_mode:
        mode = path.stat().st_mode
        if mode & OTHERS_MAY_READ:
            raise MasterKeyProblem(f"{where} can be read by every user; allow only its owner "
                                   f"and group (chmod 440 or 400).")
    data = bytearray(path.read_bytes())
    try:
        key = _parse(bytes(data), where)
    finally:
        wipe(data)
    return MasterKey(key=key, source=where, id=key_id(key))


# =============================================================================
# Core Logic
# =============================================================================

def load_master_key(key_file: Path | None = None) -> MasterKey | None:
    """Return the master key, or ``None`` when there is none; raise when one is unusable."""
    credentials = os.environ.get(CREDENTIALS_DIR)
    if credentials:
        path = Path(credentials) / CREDENTIAL_NAME
        if path.is_file():
            return _read(path, f"the systemd credential {CREDENTIAL_NAME}", check_mode=False)

    path = key_file or DEFAULT_KEY_FILE
    if path.is_file():
        return _read(path, f"the key file {path}", check_mode=True)
    if key_file is not None:
        raise MasterKeyProblem(f"There is no key file at {key_file}.")
    return None


def create_key_file(path: Path) -> str:
    """Write a new master key to ``path`` (owner read-only) and return its id. Never overwrites."""
    key = new_key()
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, KEY_FILE_MODE)
        with os.fdopen(descriptor, "w", encoding="ascii") as handle:
            handle.write(key.hex() + "\n")
        return key_id(key)
    finally:
        wipe(key)
