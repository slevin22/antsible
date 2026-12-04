"""The SSH host keys each organization's runs have met: its own known_hosts file.

A run starts with an empty home, so without this every connection would meet its host for the
first time, and host-key checking could only fail or be turned off. Instead each organization
keeps one file, which its runs use with ``StrictHostKeyChecking=accept-new``: a host's key is
recorded the first time a run connects, and a different key later is refused (the run fails,
saying the host's identification changed). When a key changes for a good reason (a host built
again), an organization administrator forgets the old one, and the next run records the new.
"""

# =============================================================================
# Imports
# =============================================================================

import base64
import hashlib
import os
import threading

from pathlib import Path
from typing  import Any


# =============================================================================
# Constants
# =============================================================================

ORGS_FOLDER = "orgs"
FOLDER      = "ssh"
FILE        = "known_hosts"
# What Ansible's ssh connection is given, after its own options: so a project that turns
# host-key checking off (host_key_checking = False) still has it off.
SSH_OPTIONS = ("-o UserKnownHostsFile={path} -o StrictHostKeyChecking=accept-new "
               "-o HashKnownHosts=no")
# Words OpenSSH says when a host's key is not the one recorded.
CHANGED_WORDS = ("REMOTE HOST IDENTIFICATION HAS CHANGED", "Host key verification failed")


# =============================================================================
# Helpers
# =============================================================================

def fingerprint(key: str) -> str:
    """A key's SHA256 fingerprint, as ``ssh-keygen -l`` shows it."""
    try:
        blob = base64.b64decode(key, validate=True)
    except ValueError:
        return ""
    return "SHA256:" + base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("=")


def _names(field: str) -> list[str]:
    """The host names of a known_hosts line's first field: a list, each maybe [host]:port."""
    return [name for name in field.split(",") if name]


def _bare(name: str) -> str:
    """A host name without the brackets and port OpenSSH adds for a port other than 22."""
    if name.startswith("[") and "]:" in name:
        return name[1:name.index("]:")]
    return name


def changed_key(text: str) -> bool:
    """Whether what SSH said means a host's key was not the one recorded."""
    return any(words in text for words in CHANGED_WORDS)


# =============================================================================
# Core Logic
# =============================================================================

class KnownHosts:
    """Each organization's known_hosts, in the state folder: the service's own."""

    def __init__(self, state_dir: Path) -> None:
        self._root = state_dir / ORGS_FOLDER
        self._lock = threading.Lock()

    def folder(self, organization: str) -> Path:
        """The folder a run mounts to read and add to the file."""
        return self._root / organization / FOLDER

    def file(self, organization: str) -> Path:
        """The organization's known_hosts, made (empty) when it is not there yet."""
        folder = self.folder(organization)
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = folder / FILE
        if not path.exists():
            path.touch(mode=0o600)
        return path

    def ssh_options(self, organization: str) -> str:
        """What a run's ssh connections use (ANSIBLE_SSH_COMMON_ARGS)."""
        return SSH_OPTIONS.format(path=self.file(organization))

    def entries(self, organization: str) -> list[dict[str, Any]]:
        """Each host recorded: its names, key type and fingerprint, in name order."""
        try:
            lines = self.file(organization).read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        found = []
        for line in lines:
            parts = line.split()
            if len(parts) < 3 or line.lstrip().startswith(("#", "@", "|")):
                continue
            names = _names(parts[0])
            found.append({"host": _bare(names[0]), "names": names, "type": parts[1],
                          "fingerprint": fingerprint(parts[2])})
        return sorted(found, key=lambda entry: (entry["host"], entry["type"]))

    def forget(self, organization: str, host: str) -> int:
        """Remove every key recorded for ``host`` (by any of its names, any port), so the next
        run records the key it meets. Returns how many lines went."""
        with self._lock:
            path  = self.file(organization)
            lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
            kept  = [line for line in lines
                     if not line.split() or host not in {_bare(name)
                                                         for name in _names(line.split()[0])}]
            if len(kept) == len(lines):
                return 0
            temporary = path.with_suffix(".tmp")
            temporary.write_text("".join(kept), encoding="utf-8")
            os.chmod(temporary, 0o600)
            os.replace(temporary, path)
            return len(lines) - len(kept)
