"""Folders in the config folder (``antsible.d/``), opened to the antsible group.

The service runs with ``UMask=0077``, which keeps its state private. Config holds no secrets
(those are in the vault), so its folders are 0750: people added to the antsible group may read
it, to look over or back up what the pages wrote.
"""

# =============================================================================
# Imports
# =============================================================================

import os

from pathlib import Path


# =============================================================================
# Constants
# =============================================================================

CONFIG_FOLDER_MODE = 0o750


# =============================================================================
# Core Logic
# =============================================================================

def make_config_folder(path: Path, exist_ok: bool = True) -> None:
    """Make ``path`` and any missing folders above it, each readable by the group."""
    missing = []
    above   = path
    while not above.exists() and not above.is_symlink():
        missing.append(above)
        above = above.parent
    path.mkdir(parents=True, exist_ok=exist_ok)
    for made in missing:
        os.chmod(made, CONFIG_FOLDER_MODE)
