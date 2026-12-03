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
