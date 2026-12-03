"""Each organization's encrypted secrets, in one SQLite file in its state folder.

Envelope encryption, in three layers (docs/SECURITY.md 2.1): the master key seals the
organization's key; the organization's key seals one fresh data key for each version of a
secret; the data key seals the secret. Every seal names its place, so nothing opens anywhere but
where it was put. Replacing a secret deletes the old version; removing it deletes every copy.

Nothing here returns a secret to a caller that shows things to people. ``reveal`` exists only
for handing a secret to a run, and its callers wipe what they get.
"""

# =============================================================================
# Imports
# =============================================================================

import datetime
import json
import os
import sqlite3
import threading

from collections.abc import Iterator
from contextlib      import contextmanager
from dataclasses     import dataclass
from pathlib         import Path

from ansible_log_viewer.vault.master  import MasterKey
from ansible_log_viewer.vault.sealing import Sealed, key_id, new_key, seal, unseal, wipe


# =============================================================================
# Constants
# =============================================================================

ORGS_FOLDER  = "orgs"
VAULT_NAME   = "vault.db"
PRIVATE_DIR  = 0o700
PRIVATE_FILE = 0o600

SCHEMA = """
create table if not exists org_keys (
    id          text primary key,
    sealed_by   text not null,
    nonce       blob not null,
    ciphertext  blob not null,
    created_at  text not null
);
create table if not exists secrets (
    name        text not null,
    version     integer not null,
    kind        text not null,
    fields      text not null,
    set_by      text not null,
    set_at      text not null,
    data_key_by text not null,
    data_nonce  blob not null,
    data_key    blob not null,
    nonce       blob not null,
    ciphertext  blob not null,
    primary key (name, version)
);
"""

LATEST_ORG_KEY = "select * from org_keys order by created_at desc limit 1"
LATEST_VERSION = "select max(version) from secrets where name = ?"
STORED_LIST    = "select name, kind, fields, version, set_by, set_at from secrets order by name"


# =============================================================================
# Types
# =============================================================================

class VaultClosed(Exception):
    """There is no master key, so nothing can be stored or used."""


@dataclass(frozen=True)
class SecretInfo:
    """What may be shown about a stored secret: never its value."""

    name   : str
    kind   : str
    fields : tuple[str, ...]
    version: int
    set_by : str
    set_at : str


# =============================================================================
# Helpers
# =============================================================================

def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def _sealed(row: sqlite3.Row, key_column: str, nonce_column: str, text_column: str) -> Sealed:
    return Sealed(row[key_column], bytes(row[nonce_column]), bytes(row[text_column]))


# =============================================================================
# Core Logic
# =============================================================================

class OrgVault:
    """One organization's secrets. Every call opens its own connection, so threads may share it."""

    def __init__(self, path: Path, organization: str, master: MasterKey | None) -> None:
        self.path         = path
        self.organization = organization
        self._master      = master
        self._lock        = threading.Lock()

    # -- storage --------------------------------------------------------------

    @contextmanager
    def _database(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(mode=PRIVATE_DIR, parents=True, exist_ok=True)
        if not self.path.exists():
            os.close(os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, PRIVATE_FILE))
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        try:
            # Write-ahead logging: readers never wait for the one writer.
            connection.execute("pragma journal_mode = wal")
            connection.executescript(SCHEMA)
            with connection:
                yield connection
        finally:
            connection.close()

    # -- the organization's key -----------------------------------------------

    def _org_key(self, database: sqlite3.Connection) -> tuple[str, bytearray]:
        """The organization's key, made on first use. Sealed under the master key."""
        if self._master is None:
            raise VaultClosed
        place = ("org-key", self.organization)
        row   = database.execute(LATEST_ORG_KEY).fetchone()
        if row is not None:
            key = unseal(self._master.key, _sealed(row, "sealed_by", "nonce", "ciphertext"),
                         (*place, row["id"]))
            return row["id"], key

        key  = new_key()
        name = os.urandom(8).hex()
        made = seal(self._master.key, key, (*place, name))
        database.execute("insert into org_keys values (?, ?, ?, ?, ?)",
                         (name, made.key_id, made.nonce, made.ciphertext, _now()))
        return name, key

    # -- secrets --------------------------------------------------------------

    def put(self, name: str, kind: str, values: dict[str, str], who: str) -> SecretInfo:
        """Store a new version of a secret, replacing any older one."""
        payload = bytearray(json.dumps(values, separators=(",", ":")).encode("utf-8"))
        with self._lock, self._database() as database:
            org_key_id, org_key = self._org_key(database)
            row = database.execute(LATEST_VERSION, (name,)).fetchone()
            version  = (row[0] or 0) + 1
            data_key = new_key()
            try:
                place  = ("secret", self.organization, name, str(version))
                wrap   = seal(org_key, data_key, ("data-key", *place[1:], org_key_id))
                sealed = seal(data_key, payload, place)
            finally:
                wipe(data_key)
                wipe(org_key)
                wipe(payload)
            fields = tuple(sorted(values))
            when   = _now()
            database.execute("delete from secrets where name = ?", (name,))
            database.execute(
                "insert into secrets values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (name, version, kind, json.dumps(fields), who, when, org_key_id,
                 wrap.nonce, wrap.ciphertext, sealed.nonce, sealed.ciphertext))
        return SecretInfo(name, kind, fields, version, who, when)

    def remove(self, name: str) -> bool:
        """Delete every copy of a secret. Return whether there was one."""
        with self._lock, self._database() as database:
            return database.execute("delete from secrets where name = ?", (name,)).rowcount > 0

    def list(self) -> list[SecretInfo]:
        """What may be shown about each stored secret."""
        with self._database() as database:
            rows = database.execute(STORED_LIST).fetchall()
        return [SecretInfo(row["name"], row["kind"], tuple(json.loads(row["fields"])),
                           row["version"], row["set_by"], row["set_at"]) for row in rows]

    def reveal(self, name: str) -> dict[str, bytearray] | None:
        """Open a secret, for handing to a run only. The caller wipes every value when done."""
        with self._database() as database:
            row = database.execute("select * from secrets where name = ?", (name,)).fetchone()
            if row is None:
                return None
            _, org_key = self._org_key(database)
        place = ("secret", self.organization, name, str(row["version"]))
        wrapped = Sealed(key_id(org_key), bytes(row["data_nonce"]), bytes(row["data_key"]))
        try:
            data_key = unseal(org_key, wrapped, ("data-key", *place[1:], row["data_key_by"]))
        finally:
            wipe(org_key)
        sealed = Sealed(key_id(data_key), bytes(row["nonce"]), bytes(row["ciphertext"]))
        try:
            payload = unseal(data_key, sealed, place)
        finally:
            wipe(data_key)
        try:
            values = json.loads(bytes(payload))
            return {field: bytearray(value.encode("utf-8")) for field, value in values.items()}
        finally:
            wipe(payload)


class Vault:
    """Every organization's secrets, under one master key."""

    def __init__(self, state_dir: Path, master: MasterKey | None) -> None:
        self._root   = state_dir / ORGS_FOLDER
        self._master = master

    @property
    def is_open(self) -> bool:
        """Whether a master key was found, so secrets can be stored and used."""
        return self._master is not None

    @property
    def source(self) -> str:
        """Where the master key came from, for the Keys page; empty when closed."""
        return self._master.source if self._master else ""

    def of(self, organization: str) -> OrgVault:
        """One organization's secrets. ``organization`` is a folder name the loader checked."""
        return OrgVault(self._root / organization / VAULT_NAME, organization, self._master)
