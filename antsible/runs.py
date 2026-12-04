"""Find recorded runs and keep their models up to date as they grow.

Where a run belongs (its organization, project, or the inventory it read) is what the server
wrote in the run's place file, beside the run folders where a run cannot write: never what the
run's own first event says, which a playbook could rewrite. A run kept before place files
existed falls back to its first event."""

# =============================================================================
# Imports
# =============================================================================

import json
import os
import socket
import shutil
import threading

from collections import OrderedDict
from pathlib     import Path
from typing      import Any

from antsible.events     import EVENTS_FILE, RUN_ID, EventReader, process_start_time
from antsible.host_facts import FACTS_FILE
from antsible.run_model  import RUNNING, RunModel


# =============================================================================
# Constants
# =============================================================================

# Above Home's limit on runs shown going (12), so polling it never evicts one it shows.
MAX_CACHED_RUNS = 16
TAIL_BYTES      = 4096
# The server's record of where each run belongs, beside the runs' own folders.
PLACES_FOLDER   = ".places"
PLACE_FIELDS    = ("organization", "project", "inventory", "source", "launched_by")
INTERRUPTED     = "interrupted"
# In a run's folder: the process on this server that holds the run's container.
HOST_PROCESS    = "host-process.json"


# =============================================================================
# Helpers
# =============================================================================

def is_still_running(start: dict[str, Any], run_dir: Path | None = None) -> bool:
    """Return whether the process that began a run is alive.

    A run in a container recorded the container's own process; Antsible wrote the process on
    this server that holds the container (podman) into the run's folder, so that one is
    checked. A run recorded on another machine is assumed alive, since its process is not
    visible.
    """
    if start.get("contained"):
        try:
            holder = json.loads((run_dir / HOST_PROCESS).read_text()) if run_dir else None
        except (OSError, ValueError):
            holder = None
        if not isinstance(holder, dict):
            return True   # Just starting: the holder is written as soon as it is.
        start = {**start, "machine": socket.gethostname(), "pid": holder.get("pid"),
                 "pid_started": holder.get("pid_started")}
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


def keep_place(root: Path, run_id: str, organization: str | None, project: str | None = None,
               inventory: str | None = None, source: str = "", launched_by: str = "") -> None:
    """Record where a run belongs, before it starts. Written by the server only, outside the
    run's folder, so the run cannot change it."""
    folder = root / PLACES_FOLDER
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = folder / f".{run_id}.tmp"
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_CLOEXEC
                         | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "w") as sink:
        json.dump({"organization": organization or "", "project": project or "",
                   "inventory": inventory or "", "source": source,
                   "launched_by": launched_by}, sink)
    os.replace(temporary, folder / f"{run_id}.json")


def place_of(root: Path, run_id: str, start: dict[str, Any]) -> dict[str, Any]:
    """Where a run belongs: its place file, or (for a run kept before there were any) its first
    event."""
    try:
        descriptor = os.open(root / PLACES_FOLDER / f"{run_id}.json",
                             os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
        with os.fdopen(descriptor, encoding="utf-8") as handle:
            found = json.load(handle)
    except (OSError, ValueError):
        found = None
    if not isinstance(found, dict):
        found = start
    return {name: found.get(name) or None for name in PLACE_FIELDS}


def read_ends(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Return a run's first event, and the last events that can be read cheaply, last first."""
    descriptor = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    with os.fdopen(descriptor, "rb") as handle:
        first = json.loads(handle.readline())
        handle.seek(0, os.SEEK_END)
        handle.seek(max(0, handle.tell() - TAIL_BYTES))
        lines = handle.read().splitlines()
    tail = []
    for line in reversed(lines):
        try:
            tail.append(json.loads(line))
        except ValueError:
            break
    return first, tail


def hosts_in_trouble(tail: list[dict[str, Any]]) -> int | None:
    """How many hosts failed or could not be reached, from a finished run's final totals.

    ``None`` when the totals are not among the events read, as for a run still going.
    """
    stats = next((event for event in tail if event.get("type") == "stats"), None)
    if stats is None:
        return None
    totals = stats.get("totals", {})
    return sum(1 for counts in totals.values()
               if counts.get("failures", 0) or counts.get("unreachable", 0))


def host_results(tail: list[dict[str, Any]]) -> dict[str, str]:
    """Each host's result in a finished run, from its final totals: failed, unreachable, changed,
    ok or skipped. Empty when the totals are not among the events read."""
    stats = next((event for event in tail if event.get("type") == "stats"), None)
    results: dict[str, str] = {}
    for host, counts in (stats or {}).get("totals", {}).items():
        results[host] = ("unreachable" if counts.get("unreachable") else
                         "failed" if counts.get("failures") else
                         "changed" if counts.get("changed") else
                         "ok" if counts.get("ok") else "skipped")
    return results


def failed_hosts(run_dir: Path) -> list[str]:
    """The hosts that failed or could not be reached in a finished run, from its final totals;
    empty when it has none (or no totals)."""
    try:
        _, tail = read_ends(run_dir / EVENTS_FILE)
    except (OSError, ValueError):
        return []
    return sorted(host for host, result in host_results(tail).items()
                  if result in ("failed", "unreachable"))


def outcome_of(recorded: str, start: dict[str, Any], run_dir: Path | None = None) -> str:
    """Return a run's outcome, noticing runs that stopped without saying so."""
    if recorded == RUNNING and start and not is_still_running(start, run_dir):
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
        self.run_dir = run_dir
        self._reader = EventReader(run_dir)

    def refresh(self) -> None:
        """Apply events written since the last call."""
        for event in self._reader.read_new():
            try:
                self.model.apply(event)
            except (KeyError, TypeError, ValueError, AttributeError):
                # An event of the wrong shape is skipped, like a line that is not one.
                self._reader.skipped += 1

    def outcome(self) -> str:
        """Return the run's current outcome."""
        return outcome_of(self.model.outcome, self.model.start, self.run_dir)


class RunStore:
    """All runs under one folder."""

    def __init__(self, root: Path) -> None:
        self._root      = root
        self._lock      = threading.Lock()
        self._cache     : OrderedDict[str, Run] = OrderedDict()
        self._described : dict[Path, tuple[tuple[int, int], dict[str, Any] | None]] = {}

    def list_runs(self) -> list[dict[str, Any]]:
        """Return a short description of each run, newest first.

        Descriptions are kept until a run's file changes, so listing many finished runs reads
        only the ones still being written.
        """
        paths = sorted(self._root.glob(f"*/{EVENTS_FILE}"), reverse=True)
        runs  = [self._described_once(path) for path in paths]
        with self._lock:
            # Runs removed by other means (retention, by hand) are forgotten too.
            for gone in self._described.keys() - set(paths):
                del self._described[gone]
        return [run for run in runs if run is not None]

    def _described_once(self, path: Path) -> dict[str, Any] | None:
        try:
            status = path.stat()
        except OSError:
            return None
        key    = (status.st_size, status.st_mtime_ns)
        cached = self._described.get(path)
        # A run still marked running may have died without writing anything, so it is looked
        # at again every time; any other run is settled until its file changes.
        if cached is not None and cached[0] == key and cached[1] is not None:
            if cached[1]["outcome"] != RUNNING:
                return cached[1]
        described = self._describe(path)
        with self._lock:
            self._described[path] = (key, described)
        return described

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

    def place(self, run_id: str, start: dict[str, Any]) -> dict[str, Any]:
        """Where a run belongs (see place_of)."""
        return place_of(self._root, run_id, start)

    def facts_of(self, run_id: str) -> dict[str, Any]:
        """The gathered facts a run kept, by host; empty when it kept none."""
        if not RUN_ID.match(run_id):
            return {}
        path = self._root / run_id / FACTS_FILE
        try:
            handle = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
            with os.fdopen(handle, encoding="ascii") as file:
                facts = json.load(file)
        except (OSError, ValueError):
            return {}
        return facts if isinstance(facts, dict) else {}

    def delete(self, run_id: str) -> bool:
        """Remove a finished run's folder. False for an unknown run or one still running."""
        if not RUN_ID.match(run_id):
            return False
        path = self._root / run_id / EVENTS_FILE
        described = self._described_once(path)
        if described is None or described["outcome"] == RUNNING:
            return False
        shutil.rmtree(self._root / run_id, ignore_errors=True)
        (self._root / PLACES_FOLDER / f"{run_id}.json").unlink(missing_ok=True)
        with self._lock:
            self._cache.pop(run_id, None)
            self._described.pop(path, None)
        return True

    @staticmethod
    def _describe(path: Path) -> dict[str, Any] | None:
        try:
            first, tail = read_ends(path)
        except (OSError, ValueError):
            return None
        last     = tail[0] if tail else {}
        ended    = last.get("t") if last.get("type") == "run_end" else None
        recorded = last.get("outcome", RUNNING) if ended is not None else RUNNING
        place    = place_of(path.parent.parent, path.parent.name, first)
        return {
            "id"          : path.parent.name,
            "playbook"    : Path(first.get("playbook", "")).name,
            "started"     : first.get("t"),
            "ended"       : ended,
            "outcome"     : outcome_of(recorded, first, path.parent),
            "trouble"     : hosts_in_trouble(tail),
            "hosts"       : host_results(tail),
            # Who started it, for a run started from a shell (ants-playbook); Antsible's own
            # runs say so in their launch records instead.
            "started_by"  : place["launched_by"] if not place["inventory"] else None,
            "organization": place["organization"],
            "project"     : place["project"],
            # Of an inventory's read: the inventory and the source read.
            **({"read_inventory": place["inventory"], "read_source": place["source"] or "",
                "read_by": place["launched_by"]} if place["inventory"] else {}),
        }
