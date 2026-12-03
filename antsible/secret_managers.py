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
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time

from antsible.vault.sealing import wipe
from antsible.processes     import run_bounded


# =============================================================================
# Constants
# =============================================================================

REFERENCE      = re.compile(r"^op://[^\s/][^\s]*$")
TIME_LIMIT_S   = 20
CACHE_SECONDS  = 45
CACHE_ENTRIES  = 256
MAX_SECRET     = 64 * 1024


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

    def _fetch(self, reference: str) -> bytearray:
        program = shutil.which("op")
        if program is None:
            raise ManagerFailed("1Password's op command is not installed on this server.")
        with tempfile.TemporaryDirectory(prefix="antsible-op-") as home:
            os.chmod(home, 0o700)
            env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": home,
                   "OP_CONFIG_DIR": home, "OP_SERVICE_ACCOUNT_TOKEN": self._token.decode(),
                   "LANG": "C.UTF-8"}
            try:
                # A list, never a shell; the reference was checked above and comes last.
                done = run_bounded([program, "read", "--no-newline", reference],
                                      env=env, capture_output=True, timeout=TIME_LIMIT_S,
                                      check=False)
            except subprocess.TimeoutExpired as error:
                raise ManagerFailed("1Password took too long to answer.") from error
            finally:
                env.clear()
        if done.returncode != 0:
            said = done.stderr.decode("utf-8", "replace").strip().splitlines()
            reason = said[-1] if said else f"op stopped with code {done.returncode}"
            if "rate limit" in reason.lower():
                reason = "1Password's rate limit was reached; try again later"
            raise ManagerFailed(f"1Password could not read {reference}: {reason[:300]}.")
        if len(done.stdout) > MAX_SECRET:
            raise ManagerFailed(f"{reference} is larger than 64 KiB.")
        return bytearray(done.stdout)
