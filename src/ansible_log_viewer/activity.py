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
import time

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

# Refusals each person may add to the log in a minute; more are counted, not listed.
REFUSALS_PER_MINUTE = 5
REFUSAL_WINDOW_S    = 60.0
MAX_TRACKED         = 4096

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
        # Refusals per organization and person in the current minute: when it began, how many
        # were written, and how many more were only counted.
        self._refusals: dict[tuple[str, str], list[float]] = {}

    def _path(self, organization: str) -> Path:
        return self._folder / organization / LOG_NAME

    def _refusal_allowed(self, organization: str, actor: str) -> tuple[bool, str]:
        """Whether a refusal is written, and a note to write before it. Each person's refusals
        are written up to REFUSALS_PER_MINUTE a minute; the rest are counted, and the count is
        written with the next refusal after the minute, so a flood cannot fill the log."""
        now  = time.monotonic()
        key  = (organization, actor)
        seen = self._refusals.get(key)
        if seen is None or now - seen[0] >= REFUSAL_WINDOW_S:
            counted = int(seen[2]) if seen is not None else 0
            self._refusals[key] = [now, 1.0, 0.0]
            if len(self._refusals) > MAX_TRACKED:
                oldest = min(self._refusals, key=lambda item: self._refusals[item][0])
                del self._refusals[oldest]
            note = (f"{counted} more refusal{'s' if counted != 1 else ''} in the minute before "
                    f"were counted, not listed") if counted else ""
            return True, note
        if seen[1] < REFUSALS_PER_MINUTE:
            seen[1] += 1
            return True, ""
        seen[2] += 1
        return False, ""

    def record(self, organization: str, actor: str, action: str, *, thing: str = "",
               outcome: str = "done", detail: str = "", request: str = "") -> None:
        """Add one entry. ``organization`` is a folder name the config loader has checked."""
        if action == "refused":
            with self._lock:
                written, note = self._refusal_allowed(organization, actor)
            if note:
                self._write(organization, actor, "refused", thing="", outcome="counted",
                            detail=note, request="")
            if not written:
                return
        self._write(organization, actor, action, thing=thing, outcome=outcome, detail=detail,
                    request=request)

    def _write(self, organization: str, actor: str, action: str, *, thing: str, outcome: str,
               detail: str, request: str) -> None:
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
