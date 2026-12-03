"""Writing a state file in one step: readers see the old file or the new one, never half of
either, and two writers at once never share a temporary file."""

# =============================================================================
# Imports
# =============================================================================

import os
import tempfile

from pathlib import Path


# =============================================================================
# Core Logic
# =============================================================================

def write_private(path: Path, text: str) -> None:
    """Replace ``path`` with ``text``, readable only by the server's user from the start."""
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(text)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
