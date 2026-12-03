"""The activity log: who did what, when, kept per organization and only ever added to.

Each organization has its own file, so one organization's record never shows another's. Values
are written as JSON, which escapes line breaks, so an entry can never forge another. Secrets are
never passed in: callers describe what happened, not the values involved.
"""

# =============================================================================
# Imports
# =============================================================================

import datetime
import json
import os
import tempfile
import threading

from collections import deque
from pathlib     import Path
from typing      import Any

from ansible_log_viewer.auth.identity import Identity


# =============================================================================
# Constants
# =============================================================================

ORGS_FOLDER   = "orgs"
LOG_NAME      = "activity.jsonl"
PRIVATE_DIR   = 0o700
PRIVATE_FILE  = 0o600
MAX_DETAIL    = 500
DEFAULT_LIMIT = 200
MAX_LIMIT     = 2000

SYSTEM = "antsible"


# =============================================================================
# Helpers
# =============================================================================

def _time_of(line: str) -> str:
    """An entry's time, as written; an entry that cannot be read counts as new, so it is kept."""
    try:
        found = json.loads(line).get("time", "")
    except (ValueError, AttributeError):
        return "~"
    return found if isinstance(found, str) else "~"


def who(identity: Identity | None) -> str:
    """Name a person the way grants do, or the server itself."""
    return f"{identity.method}:{identity.username}" if identity is not None else SYSTEM


def _clip(value: Any) -> str:
    text = str(value)
    return text if len(text) <= MAX_DETAIL else text[:MAX_DETAIL] + "…"


# =============================================================================
# Core Logic
# =============================================================================

class ActivityLog:
    """Appends entries to each organization's activity file and reads back the latest."""

    def __init__(self, state_dir: Path) -> None:
        self._folder = state_dir / ORGS_FOLDER
        self._lock   = threading.Lock()

    def _path(self, organization: str) -> Path:
        return self._folder / organization / LOG_NAME

    def record(self, organization: str, actor: str, action: str, *, thing: str = "",
               outcome: str = "done", detail: str = "", request: str = "") -> None:
        """Add one entry. ``organization`` is a folder name the config loader has checked."""
        entry = {
            "time"   : datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
            "who"    : _clip(actor),
            "action" : _clip(action),
            "thing"  : _clip(thing),
            "outcome": _clip(outcome),
            "detail" : _clip(detail),
            "request": _clip(request),
        }
        line = json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "\n"
        path = self._path(organization)
        with self._lock:
            path.parent.mkdir(mode=PRIVATE_DIR, parents=True, exist_ok=True)
            descriptor = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, PRIVATE_FILE)
            with os.fdopen(descriptor, "a", encoding="utf-8") as handle:
                handle.write(line)

    def prune(self, organization: str, before: datetime.datetime) -> int:
        """Remove entries older than ``before``; returns how many. The file is rewritten in
        one step, so a reader sees it whole, before or after."""
        path = self._path(organization)
        if not path.is_file():
            return 0
        cutoff = before.isoformat(timespec="seconds")
        with self._lock:
            with path.open(encoding="utf-8") as handle:
                lines = handle.readlines()
            kept = [line for line in lines if _time_of(line) >= cutoff]
            removed = len(lines) - len(kept)
            if removed:
                descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=".activity-")
                with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                    handle.writelines(kept)
                os.chmod(temporary, PRIVATE_FILE)
                os.replace(temporary, path)
        return removed

    def latest(self, organization: str, limit: int = DEFAULT_LIMIT) -> list[dict[str, Any]]:
        """Return up to ``limit`` of an organization's newest entries, newest first."""
        path  = self._path(organization)
        limit = max(1, min(limit, MAX_LIMIT))
        if not path.is_file():
            return []
        with self._lock, path.open(encoding="utf-8") as handle:
            lines = deque(handle, maxlen=limit)
        entries = []
        for line in reversed(lines):
            try:
                entries.append(json.loads(line))
            except ValueError:
                continue
        return entries
