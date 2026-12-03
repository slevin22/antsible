"""Find recorded runs and keep their models up to date as they grow."""

# =============================================================================
# Imports
# =============================================================================

import json
import os
import socket
import threading

from collections import OrderedDict
from pathlib     import Path
from typing      import Any

from ansible_log_viewer.events import EVENTS_FILE, RUN_ID, EventReader, process_start_time
from ansible_log_viewer.model  import RUNNING, RunModel


# =============================================================================
# Constants
# =============================================================================

MAX_CACHED_RUNS = 8
TAIL_BYTES      = 4096
INTERRUPTED     = "interrupted"


# =============================================================================
# Helpers
# =============================================================================

def is_still_running(start: dict[str, Any]) -> bool:
    """Return whether the process that began a run is alive.

    A run recorded on another machine is assumed alive, since its process is not visible.
    """
    if start.get("machine") != socket.gethostname():
        return True
    started = start.get("pid_started")
    if started is not None:
        return process_start_time(start["pid"]) == started
    try:
        os.kill(start["pid"], 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


def read_ends(path: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return a run's first event, and its last event when that can be read cheaply."""
    with path.open("rb") as handle:
        first = json.loads(handle.readline())
        handle.seek(0, os.SEEK_END)
        handle.seek(max(0, handle.tell() - TAIL_BYTES))
        lines = handle.read().splitlines()
    try:
        return first, json.loads(lines[-1])
    except (IndexError, ValueError):
        return first, {}


def outcome_of(recorded: str, start: dict[str, Any]) -> str:
    """Return a run's outcome, noticing runs that stopped without saying so."""
    if recorded == RUNNING and start and not is_still_running(start):
        return INTERRUPTED
    return recorded


# =============================================================================
# Core Logic
# =============================================================================

class Run:
    """One recorded run, read incrementally. Hold ``lock`` while using ``model``."""

    def __init__(self, run_dir: Path) -> None:
        self.lock    = threading.Lock()
        self.model   = RunModel()
        self._reader = EventReader(run_dir)

    def refresh(self) -> None:
        """Apply events written since the last call."""
        for event in self._reader.read_new():
            self.model.apply(event)

    def outcome(self) -> str:
        """Return the run's current outcome."""
        return outcome_of(self.model.outcome, self.model.start)


class RunStore:
    """All runs under one folder."""

    def __init__(self, root: Path) -> None:
        self._root  = root
        self._lock  = threading.Lock()
        self._cache : OrderedDict[str, Run] = OrderedDict()

    def list_runs(self) -> list[dict[str, Any]]:
        """Return a short description of each run, newest first."""
        paths = sorted(self._root.glob(f"*/{EVENTS_FILE}"), reverse=True)
        runs  = (self._describe(path) for path in paths)
        return [run for run in runs if run is not None]

    def get(self, run_id: str) -> Run | None:
        """Return a run by its identifier, or None if there is no such run."""
        if not RUN_ID.match(run_id):
            return None
        run_dir = self._root / run_id
        if not (run_dir / EVENTS_FILE).is_file():
            return None

        with self._lock:
            run = self._cache.pop(run_id, None) or Run(run_dir)
            self._cache[run_id] = run
            while len(self._cache) > MAX_CACHED_RUNS:
                self._cache.popitem(last=False)
        return run

    @staticmethod
    def _describe(path: Path) -> dict[str, Any] | None:
        try:
            first, last = read_ends(path)
        except (OSError, ValueError):
            return None
        recorded = last.get("outcome", RUNNING) if last.get("type") == "run_end" else RUNNING
        return {
            "id"          : path.parent.name,
            "playbook"    : Path(first.get("playbook", "")).name,
            "started"     : first.get("t"),
            "outcome"     : outcome_of(recorded, first),
            "organization": first.get("organization") or None,
            "project"     : first.get("project") or None,
        }
