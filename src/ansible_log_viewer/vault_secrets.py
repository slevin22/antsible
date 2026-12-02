"""Find values that are vault-encrypted at rest so they can be masked in output.

ansible-core before 2.19 forgets that a value came from an encrypted file once it has been
loaded, so the files themselves are located and their decrypted values collected.
"""

# =============================================================================
# Imports
# =============================================================================

import os

from collections.abc import Iterable, Iterator
from pathlib         import Path
from typing          import Any


# =============================================================================
# Constants
# =============================================================================

VAULT_HEADER   = b"$ANSIBLE_VAULT;"
INLINE_TAG     = b"!vault"
MAX_FILE_BYTES = 2_000_000
SKIPPED_DIRS   = frozenset({".git", ".venv", "venv", "node_modules", "__pycache__", ".cache"})
YAML_SUFFIXES  = frozenset({"", ".yml", ".yaml", ".json", ".vault"})

# AnsibleVaultEncryptedUnicode is used up to 2.18, EncryptedString from 2.19.
ENCRYPTED_TYPES = frozenset({"AnsibleVaultEncryptedUnicode", "EncryptedString"})


# =============================================================================
# Helpers
# =============================================================================

def candidate_files(roots: Iterable[Path]) -> Iterator[Path]:
    """Yield files under the given roots that could hold Ansible variables."""
    for root in roots:
        if root.is_file():
            yield root
            continue
        for folder, names, files in os.walk(root):
            names[:] = [name for name in names if name not in SKIPPED_DIRS]
            for name in files:
                path = Path(folder, name)
                if path.suffix.lower() in YAML_SUFFIXES:
                    yield path


def read_if_small(path: Path) -> bytes:
    """Return a file's contents, or nothing when it is large or unreadable."""
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return b""
        return path.read_bytes()
    except OSError:
        return b""


def encrypted_leaves(value: Any) -> Iterator[str]:
    """Yield the plaintext of each inline-encrypted value in loaded YAML."""
    if type(value).__name__ in ENCRYPTED_TYPES:
        yield str(value)
    elif isinstance(value, dict):
        for child in value.values():
            yield from encrypted_leaves(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            yield from encrypted_leaves(child)


# =============================================================================
# Core Logic
# =============================================================================

class VaultScanner:
    """Collects decrypted vault values, visiting each file once."""

    def __init__(self, loader: Any) -> None:
        self._loader    = loader
        self._seen      : set[Path] = set()
        self.unreadable : list[str] = []

    def scan(self, roots: Iterable[Path]) -> Iterator[Any]:
        """Yield secret values from files under the roots not already visited."""
        for path in candidate_files(roots):
            real = path.resolve()
            if real in self._seen:
                continue
            self._seen.add(real)
            yield from self._secrets_in(real)

    def _secrets_in(self, path: Path) -> Iterator[Any]:
        content   = read_if_small(path)
        encrypted = content.startswith(VAULT_HEADER)
        if not encrypted and INLINE_TAG not in content:
            return

        # A file this run has no password for cannot contribute secrets to its output, and
        # an encrypted file need not be YAML; neither should stop the playbook.
        try:
            data    = self._loader.load_from_file(str(path), unsafe=True)
            secrets = [data] if encrypted else list(encrypted_leaves(data))
        except Exception:
            self.unreadable.append(str(path))
            return
        yield from secrets
