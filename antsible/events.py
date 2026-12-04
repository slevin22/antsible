"""Append-only event storage: one directory per run, one JSON object per line."""

# =============================================================================
# Imports
# =============================================================================

import json
import os
import re
import socket
import time

from pathlib import Path
from typing  import Any

from antsible.host_facts import FACTS_FILE
from antsible.redaction  import Redactor


# =============================================================================
# Constants
# =============================================================================

EVENTS_FILE    = "events.jsonl"
LOG_FILE       = "ordered.log"
SCHEMA_VERSION = 1
MAX_TEXT       = 1_000_000
PRIVATE_DIR    = 0o700
PRIVATE_FILE   = 0o600
# A run recorded into the server's shared runs folder (ants-playbook, by a member of the
# antsible group) is the group's too, so the server can read it and, later, remove it.
SHARED_VARIABLE = "ANTSIBLE_RUN_SHARED"
SHARED_DIR      = 0o2770
SHARED_FILE     = 0o660


def run_dir_mode() -> int:
    """The mode a run's folder is made with: private, or the group's in the shared folder."""
    return SHARED_DIR if os.environ.get(SHARED_VARIABLE) == "1" else PRIVATE_DIR


def run_file_mode() -> int:
    """The mode a run's files are made with: private, or the group's in the shared folder."""
    return SHARED_FILE if os.environ.get(SHARED_VARIABLE) == "1" else PRIVATE_FILE

# Identifiers the pages need intact to match events to hosts and tasks. They hold names
# Ansible already shows, never task output.
STRUCTURAL = frozenset({"uuid", "host", "hosts", "status", "totals"})

RUN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,150}$")

DEFAULT_RUN_DIR = "~/.local/share/antsible/runs"


# =============================================================================
# Helpers
# =============================================================================

def new_run_id(playbook: str) -> str:
    """Return a sortable, filesystem-safe identifier for a run."""
    stem = re.sub(r"[^A-Za-z0-9_-]+", "-", Path(playbook).stem).strip("-") or "playbook"
    return f"{time.strftime('%Y%m%d-%H%M%S')}-{stem[:60]}-{os.getpid()}"


def process_start_time(pid: int) -> str | None:
    """Return the kernel's start time for a process, which tells reused PIDs apart."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    return stat.rpartition(")")[2].split()[19]


def shorten(value: Any) -> Any:
    """Trim very long strings so one result cannot make a run unviewable."""
    if isinstance(value, str) and len(value) > MAX_TEXT:
        return f"{value[:MAX_TEXT]}\n[{len(value) - MAX_TEXT} more characters not kept]"
    if isinstance(value, dict):
        return {key: shorten(child) for key, child in value.items()}
    if isinstance(value, list):
        return [shorten(child) for child in value]
    return value


# =============================================================================
# Core Logic
# =============================================================================

class EventWriter:
    """Redacts events and appends each one with a single write.

    Forked Ansible workers inherit the open descriptor. A single O_APPEND write per line
    keeps their lines whole without any locking.
    """

    def __init__(self, run_dir: Path, redactor: Redactor) -> None:
        # Antsible makes a run's folder before it starts (to mount it into the run's container),
        # so the folder may exist; its events file never does, so no run is written twice.
        run_dir.mkdir(mode=run_dir_mode(), parents=True, exist_ok=True)
        self.run_dir  = run_dir
        self.redactor = redactor
        self._handle  = os.open(
            run_dir / EVENTS_FILE,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_APPEND | os.O_CLOEXEC | os.O_NOFOLLOW,
            run_file_mode(),
        )

    def write(self, kind: str, **fields: Any) -> None:
        """Append one event; the original values never reach the file."""
        event = {"type": kind, "t": round(time.time(), 3), **self._safe(fields)}
        line  = json.dumps(event, ensure_ascii=True, separators=(",", ":"))
        data  = (line + "\n").encode("ascii")
        while data:
            data = data[os.write(self._handle, data):]

    def close(self) -> None:
        """Stop writing. A run written by the server (an inventory read) closes its file; one
        written by Ansible's callback ends with the process."""
        os.close(self._handle)

    def write_start(self, playbook: str, ansible_version: str, organization: str = "",
                    project: str = "", launched_by: str = "") -> None:
        """Append the event that opens a run, with the organization and project it belongs to
        and, for a run started from a shell, who started it."""
        pid = os.getpid()
        self.write(
            "run_start",
            schema       = SCHEMA_VERSION,
            playbook     = playbook,
            ansible      = ansible_version,
            organization = organization,
            project      = project,
            launched_by  = launched_by,
            machine      = socket.gethostname(),
            # In a container its process is the container's own; Antsible tracks the holder.
            contained    = os.environ.get("ANTSIBLE_CONTAINED") == "1",
            pid          = pid,
            pid_started  = process_start_time(pid),
        )

    def write_facts(self, facts: dict[str, dict[str, Any]]) -> None:
        """Save the hosts' gathered facts (already cut to the allowlist), masked as events are,
        once, beside the events."""
        try:
            safe = {self.redactor.host_name(host): shorten(self.redactor.redact(values))
                    for host, values in facts.items()}
        except Exception:  # A fact that cannot be masked is not kept at all.
            return
        handle = os.open(self.run_dir / FACTS_FILE,
                         os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC | os.O_NOFOLLOW,
                         run_file_mode())
        with os.fdopen(handle, "w", encoding="ascii") as file:
            json.dump(safe, file, ensure_ascii=True)

    def _hosts(self, key: str, value: Any) -> Any:
        """Host names in the structural fields, shown in full unless a whole name is a secret."""
        named = self.redactor.host_name
        if key == "host":
            return named(value)
        if key == "hosts" and isinstance(value, list):
            return [named(item) for item in value]
        if key == "totals" and isinstance(value, dict):
            return {named(host): counts for host, counts in value.items()}
        return value

    def _safe(self, fields: dict[str, Any]) -> dict[str, Any]:
        # If masking itself fails, the data is withheld rather than written unmasked.
        structural = {key: self._hosts(key, value) for key, value in fields.items()
                      if key in STRUCTURAL}
        content    = {key: value for key, value in fields.items() if key not in STRUCTURAL}
        try:
            return {**structural, **shorten(self.redactor.redact(content))}
        except Exception as error:
            return {**structural, "withheld": f"masking failed: {type(error).__name__}"}


# =============================================================================
# Reading
# =============================================================================

class EventReader:
    """Reads complete lines from a growing event file, remembering its position."""

    def __init__(self, run_dir: Path) -> None:
        self._path   = run_dir / EVENTS_FILE
        self._offset = 0
        # Lines that could not be read (a write cut short by a full disk, say): skipped, and
        # counted so the page can say so.
        self.skipped = 0

    def read_new(self) -> list[dict[str, Any]]:
        """Return events appended since the previous call. A line that is not an event is
        skipped, never allowed to stop the lines after it from being read."""
        # Never through a link: a run could swap its file for one to another run's.
        descriptor = os.open(self._path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
        with os.fdopen(descriptor, "rb") as handle:
            handle.seek(self._offset)
            data = handle.read()

        complete      = data[:data.rfind(b"\n") + 1]
        self._offset += len(complete)
        events: list[dict[str, Any]] = []
        for line in complete.splitlines():
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except ValueError:
                event = None
            if isinstance(event, dict):
                events.append(event)
            else:
                self.skipped += 1
        return events
