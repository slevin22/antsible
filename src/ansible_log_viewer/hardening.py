"""Hardening the server process before it handles any secret (docs/SECURITY.md 2.5).

No core dumps, so a crash never writes keys or secrets to disk; and on Linux, not dumpable, so
other processes of the same user cannot attach to it and read its memory. Child processes
inherit the core limit, so runs leave no core dumps either.
"""

# =============================================================================
# Imports
# =============================================================================

import ctypes
import ctypes.util
import logging
import resource
import sys


# =============================================================================
# Constants
# =============================================================================

PR_SET_DUMPABLE = 4

LOGGER = logging.getLogger(__name__)


# =============================================================================
# Core Logic
# =============================================================================

def harden_process() -> list[str]:
    """Turn off core dumps and, on Linux, attaching. Return what could not be done."""
    missed = []
    try:
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    except (ValueError, OSError) as error:
        missed.append(f"core dumps could not be turned off: {error}")
    if sys.platform.startswith("linux"):
        library = ctypes.util.find_library("c")
        libc    = ctypes.CDLL(library, use_errno=True) if library else None
        if libc is None or libc.prctl(PR_SET_DUMPABLE, 0, 0, 0, 0) != 0:
            missed.append("the process could not be made undumpable")
    for problem in missed:
        LOGGER.warning("Hardening: %s", problem)
    return missed
