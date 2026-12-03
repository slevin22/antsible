"""Runs' private folders: where a run's keys, variables and scratch files live while it goes.

They are made in memory-backed ``$XDG_RUNTIME_DIR`` when there is one, and swept on start for
any a stopped server left behind.
"""

# =============================================================================
# Imports
# =============================================================================

import os
import shutil

from pathlib import Path

from ansible_log_viewer.handoff import shred


# =============================================================================
# Constants
# =============================================================================

PRIVATE_FOLDER = "private"
RUNTIME_FOLDER = "antsible"
MOUNT_TABLE    = Path("/proc/self/mountinfo")
IN_MEMORY      = frozenset({"tmpfs", "ramfs"})

# Why a run with secrets did not start, and what to do: safe to show anyone who may launch.
NOT_IN_MEMORY = ("This run needs secrets, and the server has no memory-backed folder to hand "
                 "them over in, so they would be written to disk. Run Antsible with "
                 "$XDG_RUNTIME_DIR set to a tmpfs folder (a systemd service gets one; see the "
                 "README), then try again.")


# =============================================================================
# Core Logic
# =============================================================================

def private_base(organization: str, on_disk: Path) -> Path:
    """Where an organization's private folders go: memory-backed $XDG_RUNTIME_DIR when there is
    one, else ``on_disk``."""
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if runtime and os.access(runtime, os.W_OK):
        return Path(runtime) / RUNTIME_FOLDER / organization
    return on_disk


def _mount_type(path: Path, table: str) -> str:
    """The file system type of the mount holding ``path``, from a mountinfo table."""
    best, kind = "", ""
    for line in table.splitlines():
        fields = line.split(" ")
        if "-" not in fields:
            continue
        point = fields[4].replace("\\040", " ")
        inside = str(path) == point or str(path).startswith(point.rstrip("/") + "/")
        if inside and len(point) >= len(best):
            best, kind = point, fields[fields.index("-") + 1]
    return kind


def in_memory(path: Path) -> bool:
    """Whether files under ``path`` live in memory (tmpfs), never on a disk."""
    try:
        table = MOUNT_TABLE.read_text(encoding="utf-8")
    except OSError:
        return False
    place = path
    while not place.exists() and place != place.parent:
        place = place.parent
    return _mount_type(place.resolve(), table) in IN_MEMORY


def make_private(base: Path, name: str, *folders: str) -> Path:
    """A new private folder ``name`` under ``base``, with ``folders`` inside, for its owner only."""
    private = base / name
    private.mkdir(mode=0o700, parents=True)
    for folder in folders:
        (private / folder).mkdir(mode=0o700)
    return private


def sweep(on_disk_bases: list[Path]) -> None:
    """Remove private folders left by runs a stopped server never cleaned up after."""
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    bases   = list(on_disk_bases)
    if runtime:
        bases += [path for path in (Path(runtime) / RUNTIME_FOLDER).glob("*") if path.is_dir()]
    for base in bases:
        for leftover in base.iterdir():
            for path in leftover.rglob("*"):
                if path.is_symlink() or path.is_file():
                    shred(path)
            shutil.rmtree(leftover, ignore_errors=True)
