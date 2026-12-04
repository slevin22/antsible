"""Secrets kept in an outside manager: 1Password, read with its ``op`` command.

A credential stores a secret reference (``op://vault/item/field``), never the value. Each
organization names, in its credentials.yml, the credential that holds its own 1Password
service-account token, so organizations never share 1Password access; that token lives in
Antsible's vault.

The token reaches ``op`` only through its environment, never its command line, and ``op`` runs
with a private, throwaway home. Values are read once per run; a cache of under a minute, in
memory only, keeps many runs starting together inside 1Password's rate limits.
"""

# =============================================================================
# Imports
# =============================================================================

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time

from typing import Any

from antsible.vault.sealing import wipe
from antsible.processes     import run_bounded


# =============================================================================
# Constants
# =============================================================================

# Spaces allowed, as 1Password's own names have them (an SSH key's field is "private key").
REFERENCE      = re.compile(r"^op://[^\s/][^\x00-\x1f]*\Z")
# A vault or item name given to op: one line, and never one that op could take for an option.
NAME           = re.compile(r"^[^\s-][^\n\r]{0,199}\Z")
MAX_LISTED     = 500
OP_PREFIX      = re.compile(r"^\[ERROR\]\s*(?:\d{4}/\d\d/\d\d \d\d:\d\d:\d\d\s*)?")
TIME_LIMIT_S   = 20
CACHE_SECONDS  = 45
CACHE_ENTRIES  = 256
MAX_SECRET     = 64 * 1024
VERSION_LIMIT_S = 5
# Said wherever a 1Password secret is needed while the server does not offer 1Password.
ONEPASSWORD_OFF = ("1Password is switched off on this server (Server settings, Secret "
                   "integrations).")


# =============================================================================
# Types
# =============================================================================

class ManagerFailed(Exception):
    """A secret could not be read from its manager. The message is safe to show."""


# =============================================================================
# Core Logic
# =============================================================================

# Values read lately, by token and reference, shared by every reader in this process.
_CACHE: dict[tuple[str, str], tuple[float, bytearray]] = {}
_CACHE_LOCK = threading.Lock()


class OnePassword:
    """Reads 1Password secret references with one organization's service-account token."""

    def __init__(self, token: bytearray) -> None:
        self._token = bytearray(token)
        self._id    = hashlib.sha256(bytes(self._token)).hexdigest()

    def close(self) -> None:
        """Forget the token."""
        wipe(self._token)

    def read(self, reference: str) -> bytearray:
        """One secret's value. Raises ManagerFailed with a plain reason."""
        if not REFERENCE.match(reference):
            raise ManagerFailed(f"“{reference}” is not a 1Password reference such as "
                                f"op://Vault/Item/field.")
        key = (self._id, reference)
        now = time.monotonic()
        with _CACHE_LOCK:
            found = _CACHE.get(key)
            if found is not None and now - found[0] < CACHE_SECONDS:
                return bytearray(found[1])
        value = self._fetch(reference)
        with _CACHE_LOCK:
            for stale, (at, kept) in list(_CACHE.items()):
                if now - at >= CACHE_SECONDS or len(_CACHE) >= CACHE_ENTRIES:
                    wipe(kept)
                    del _CACHE[stale]
            _CACHE[key] = (now, bytearray(value))
        return value

    # -- browsing, to build references: names only, never a value ---------------------------

    def vaults(self) -> list[str]:
        """The names of the vaults the token can see, which also proves the token works."""
        return sorted(str(vault.get("name", "")) for vault in
                      self._json(["vault", "list"], "list the vaults it may read")
                      if vault.get("name"))[:MAX_LISTED]

    def items(self, vault: str) -> list[str]:
        """The titles of the items in one vault."""
        return sorted(str(item.get("title", "")) for item in
                      self._json(["item", "list", "--vault", _name(vault)],
                                 f"list the items in {vault}")
                      if item.get("title"))[:MAX_LISTED]

    def fields(self, vault: str, item: str) -> list[dict[str, str]]:
        """An item's fields as label and section, for references: op returns their values too,
        which are dropped here and never leave the server."""
        found = self._json(["item", "get", _name(item), "--vault", _name(vault)],
                           f"open {item} in {vault}")
        fields = found.get("fields", []) if isinstance(found, dict) else []
        listed = []
        for field in fields:
            label   = str(field.get("label") or field.get("id") or "")
            section = str((field.get("section") or {}).get("label") or "")
            kind    = str(field.get("type", "")).lower()
            field.clear()
            if label:
                listed.append({"label": label, "section": section, "type": kind})
        return listed

    def _json(self, command: list[str], what: str) -> Any:
        output = self._run([*command, "--format", "json"], what)
        try:
            return json.loads(output.decode("utf-8"))
        except ValueError as error:
            raise ManagerFailed("1Password answered with something that is not JSON.") from error
        finally:
            wipe(output)

    def _fetch(self, reference: str) -> bytearray:
        value = self._run(["read", "--no-newline", reference], f"read {reference}")
        if len(value) > MAX_SECRET:
            wipe(value)
            raise ManagerFailed(f"{reference} is larger than 64 KiB.")
        return value

    def _run(self, arguments: list[str], what: str) -> bytearray:
        """op's output for ``arguments``, with the token in its environment only."""
        program = shutil.which("op")
        if program is None:
            raise ManagerFailed("1Password's op command is not installed on this server.")
        with tempfile.TemporaryDirectory(prefix="antsible-op-") as home:
            os.chmod(home, 0o700)
            env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": home,
                   "OP_CONFIG_DIR": home, "OP_SERVICE_ACCOUNT_TOKEN": self._token.decode(),
                   "LANG": "C.UTF-8"}
            try:
                # A list, never a shell; references and names were checked before.
                done = run_bounded([program, *arguments],
                                      env=env, capture_output=True, timeout=TIME_LIMIT_S,
                                      check=False)
            except subprocess.TimeoutExpired as error:
                raise ManagerFailed("1Password took too long to answer.") from error
            finally:
                env.clear()
        if done.returncode != 0:
            said = done.stderr.decode("utf-8", "replace").strip().splitlines()
            # op starts its messages with "[ERROR] 2026/12/03 10:00:00"; the rest is the reason.
            reason = (OP_PREFIX.sub("", said[-1]) if said
                      else f"op stopped with code {done.returncode}")
            if "rate limit" in reason.lower():
                reason = "1Password's rate limit was reached; try again later"
            raise ManagerFailed(f"1Password could not {what}: {reason.rstrip('.')[:300]}.")
        return bytearray(done.stdout)


# =============================================================================
# Helpers
# =============================================================================

def _name(text: str) -> str:
    """A vault or item name, checked before it goes on op's command line."""
    if not isinstance(text, str) or not NAME.match(text):
        raise ManagerFailed("Vault and item names are one line, and do not start with a dash "
                            "or a space.")
    return text


def op_installed() -> bool:
    """Whether 1Password's op command is on this server."""
    return shutil.which("op") is not None


def op_version() -> str | None:
    """The installed op command's version, such as 2.30.0, or None when it is not installed or
    does not say."""
    program = shutil.which("op")
    if program is None:
        return None
    try:
        done = run_bounded([program, "--version"], env={"PATH": os.environ.get("PATH", "")},
                           capture_output=True, timeout=VERSION_LIMIT_S, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    said = done.stdout.decode("utf-8", "replace").strip().splitlines()
    return said[0][:40] if done.returncode == 0 and said else None
