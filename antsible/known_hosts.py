"""The SSH host keys each organization's runs have met: its own known_hosts file.

A run starts with an empty home, so without this every connection would meet its host for the
first time, and host-key checking could only fail or be turned off. Instead each organization
keeps one file, which its runs use with ``StrictHostKeyChecking=accept-new``: a host's key is
recorded the first time a run connects, and a different key later is refused (the run fails,
saying the host's identification changed). When a key changes for a good reason (a host built
again), an organization administrator forgets the old one, and the next run records the new.

A run never touches the organization's file. It is given a copy in its private folder, and
when it ends the server takes from that copy only lines that are host keys for names not
recorded yet. So a playbook can neither remove nor replace a recorded key, and nothing a run
leaves in its folder (a link, say) is ever written through: the server's own reads and writes
refuse links.
"""

# =============================================================================
# Imports
# =============================================================================

import base64
import contextlib
import hashlib
import os
import re
import shlex
import stat
import tempfile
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
SSH_OPTIONS = ("-o {known} -o StrictHostKeyChecking=accept-new -o HashKnownHosts=no")
# A run's copy larger than this is not read back: no organization meets so many hosts in a run.
MAX_BYTES   = 4 * 1024 * 1024
# What a line a run may add looks like: host names (maybe [host]:port), a key type, a key.
HOST_NAMES  = re.compile(r"[A-Za-z0-9_.:\[\]-]{1,255}(?:,[A-Za-z0-9_.:\[\]-]{1,255}){0,7}")
KEY_TYPE    = re.compile(r"(?:ssh|ecdsa|sk)-[A-Za-z0-9@.-]{1,80}")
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


def _read(path: Path) -> str:
    """A file's text, never through a link and never more than MAX_BYTES; "" when it is not a
    plain file that can be read."""
    try:
        handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    except OSError:
        return ""
    with os.fdopen(handle, "rb") as stream:
        # A pipe or device a run left under that name is not read (it could block or never end).
        if not stat.S_ISREG(os.fstat(handle).st_mode):
            return ""
        return stream.read(MAX_BYTES).decode("utf-8", "replace")


def _write(path: Path, text: str) -> None:
    """Replace a file's text all at once, through a new file of a name nobody chose."""
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".known_hosts.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text)
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except OSError:
        with contextlib.suppress(OSError):
            os.unlink(temporary)
        raise


def host_key(line: str) -> tuple[list[str], str] | None:
    """The names and key type of a line that records a host's key and nothing else (no marker,
    no hashed name, no options), or None."""
    parts = line.split()
    if len(parts) != 3 or not HOST_NAMES.fullmatch(parts[0]) or not KEY_TYPE.fullmatch(parts[1]) \
            or not fingerprint(parts[2]):
        return None
    return _names(parts[0]), parts[1]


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
        """The folder the organization's file is in. Runs are never given it."""
        return self._root / organization / FOLDER

    def file(self, organization: str) -> Path:
        """The organization's known_hosts, made (empty) when it is not there yet. Anything
        else of that name (a link or a folder, left when runs could still write here) is
        replaced by an empty file."""
        folder = self.folder(organization)
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = folder / FILE
        if path.is_symlink() or (path.exists() and not path.is_file()):
            with contextlib.suppress(OSError):
                path.unlink()
        if not path.exists():
            _write(path, "")
        return path

    def copy_for(self, organization: str, private: Path) -> Path:
        """A run's own copy of the file, in its private folder, to check against and add to."""
        with self._lock:
            text = _read(self.file(organization))
        copy = private / FILE
        handle = os.open(copy, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text)
        return copy

    @staticmethod
    def ssh_options(copy: Path) -> str:
        """What a run's ssh connections use, given its copy; the path quoted, since one with a
        space would break the option. Given as both ANSIBLE_SSH_COMMON_ARGS and
        ANSIBLE_SSH_EXTRA_ARGS (see ssh_environment)."""
        return SSH_OPTIONS.format(known=shlex.quote(f"UserKnownHostsFile={copy}"))

    @classmethod
    def ssh_environment(cls, copy: Path) -> dict[str, str]:
        """The variables that give a run's ssh connections the organization's host keys. A
        host's own ``ansible_ssh_common_args`` (a jump host, say) replaces the first and its
        ``ansible_ssh_extra_args`` the second, so both carry the options: whichever a host
        sets, the other still does."""
        options = cls.ssh_options(copy)
        return {"ANSIBLE_SSH_COMMON_ARGS": options, "ANSIBLE_SSH_EXTRA_ARGS": options}

    def learn(self, organization: str, copy: Path) -> int:
        """Record the host keys a run met for the first time: lines of its copy that are a
        host's key, for names and key types not recorded yet. Nothing recorded is changed or
        removed by a run. Returns how many lines were added."""
        with self._lock:
            path  = self.file(organization)
            kept  = _read(path)
            known: set[tuple[str, str]] = set()
            for line in kept.splitlines():
                found = host_key(line)
                if found is not None:
                    known |= {(name, found[1]) for name in found[0]}
            added = []
            for line in _read(copy).splitlines():
                found = host_key(line)
                if found is None or any((name, found[1]) in known for name in found[0]):
                    continue
                known |= {(name, found[1]) for name in found[0]}
                added.append(" ".join(line.split()))
            if added:
                _write(path, kept + ("" if not kept or kept.endswith("\n") else "\n")
                       + "\n".join(added) + "\n")
            return len(added)

    def entries(self, organization: str) -> list[dict[str, Any]]:
        """Each host recorded: its names, key type and fingerprint, in name order."""
        try:
            lines = _read(self.file(organization)).splitlines()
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
            lines = _read(path).splitlines(keepends=True)
            kept  = [line for line in lines
                     if not line.split() or host not in {_bare(name)
                                                         for name in _names(line.split()[0])}]
            if len(kept) == len(lines):
                return 0
            _write(path, "".join(kept))
            return len(lines) - len(kept)
