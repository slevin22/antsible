"""Turn a stream of events into plays, tasks, and per-host results.

This is the one place that interprets events. The web server and the log writer read from
it, and any other front end can do the same.
"""

# =============================================================================
# Imports
# =============================================================================

import json

from collections.abc import Iterator
from dataclasses     import dataclass, field
from typing          import Any

from antsible.ordering import TaskOrder


# =============================================================================
# Constants
# =============================================================================

RUNNING        = "running"
MAX_SUMMARY    = 240
SUMMARY_FIELDS = ("msg", "stderr", "stdout", "skip_reason", "reason")
OUTPUT_FIELDS  = ("stdout", "msg", "stderr")
FAILURE_FIELDS = ("stderr", "stdout", "msg")
PROBLEMS       = frozenset({"failed", "ignored", "unreachable"})
NOT_OUTPUT     = frozenset({"changed", "failed", "skipped", "censored", "results"})


# =============================================================================
# Types
# =============================================================================

@dataclass
class Cell:
    """One host's execution of one task."""

    id        : str
    task_id   : str
    host      : str
    uuid      : str
    status    : str                  = RUNNING
    started   : float                = 0.0
    ended     : float | None         = None
    result    : dict[str, Any]       = field(default_factory=dict)
    items     : list[dict[str, Any]] = field(default_factory=list)
    retries   : list[int]            = field(default_factory=list)
    debug     : list[str]            = field(default_factory=list)
    included  : list[str]            = field(default_factory=list)
    delegated : str | None           = None
    verbose   : bool                 = False
    latest    : str                  = ""
    latest_at : float | None         = None
    version   : int                  = 0


@dataclass
class TaskGroup:
    """One task heading and every host's result beneath it."""

    id      : str
    play_id : str
    name    : str
    action  : str
    path    : str
    handler : bool
    version : int             = 0
    cells   : dict[str, Cell] = field(default_factory=dict)


@dataclass
class Play:
    """One play and its tasks."""

    id        : str
    name      : str
    hosts     : list[str]
    version   : int                   = 0
    # How its hosts go through its tasks: linear, free or host_pinned ("" for a run recorded
    # before this was kept, which is read as linear).
    strategy  : str                   = ""
    notices   : list[str]             = field(default_factory=list)
    tasks     : dict[str, TaskGroup]  = field(default_factory=dict)
    order     : TaskOrder             = field(default_factory=TaskOrder)
    last_task : dict[str, str]        = field(default_factory=dict)
    last_main : dict[str, str]        = field(default_factory=dict)
    arrivals  : dict[tuple[str, ...], list[str]] = field(default_factory=dict)

    def ordered_tasks(self) -> list[TaskGroup]:
        """Return tasks in playbook order."""
        return [self.tasks[task_id] for task_id in self.order.sorted()]

    def ordered_cells(self, task: TaskGroup) -> list[Cell]:
        """Return a task's results in inventory order."""
        position = {host: index for index, host in enumerate(self.hosts)}
        return sorted(task.cells.values(), key=lambda cell: position.get(cell.host, len(position)))


# =============================================================================
# Helpers
# =============================================================================

def summarize(result: dict[str, Any]) -> str:
    """Return the first line of whatever best describes a result."""
    for name in SUMMARY_FIELDS:
        text = result.get(name)
        if isinstance(text, str) and text.strip():
            return text.strip().splitlines()[0][:MAX_SUMMARY]
    return ""


def last_line(value: Any) -> str:
    """Return the last non-empty line of a value, shortened for display."""
    text  = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1][:MAX_SUMMARY] if lines else ""


def output_line(result: dict[str, Any], status: str, verbose: bool = False) -> str:
    """Return the last line a result printed, or nothing when it printed nothing.

    ``verbose`` marks results Ansible prints in full, such as ``debug`` with ``var``, whose
    output sits under a name of its own.
    """
    if status == "skipped":
        return ""
    if "censored" in result:
        return "(hidden by no_log)"

    for name in FAILURE_FIELDS if status in PROBLEMS else OUTPUT_FIELDS:
        if result.get(name):
            return last_line(result[name])
    if not verbose:
        return ""
    printed = {key: value for key, value in result.items()
               if key not in NOT_OUTPUT and not key.startswith("_ansible_")}
    return last_line(printed) if printed else ""


# =============================================================================
# Core Logic
# =============================================================================

class RunModel:
    """The current state of a run. Feed it events with :meth:`apply`."""

    def __init__(self) -> None:
        self.start    : dict[str, Any] = {}
        self.ended    : float | None   = None
        self.outcome  : str            = RUNNING
        self.totals   : dict[str, Any] = {}
        self.plays    : list[Play]     = []
        self.cells    : dict[str, Cell] = {}
        self.version  = 0
        self._tasks   : dict[str, dict[str, Any]]        = {}
        self._open    : dict[tuple[str, str], Cell]      = {}
        self._handlers = {
            "run_start"  : self._on_run_start,
            "run_end"    : self._on_run_end,
            "play_start" : self._on_play_start,
            "notice"     : self._on_notice,
            "stats"      : self._on_stats,
            "task"       : self._on_task,
            "host_start" : self._on_host_start,
            "host_result": self._on_host_result,
            "item_result": self._on_item_result,
            "retry"      : self._on_retry,
            "include"    : self._on_include,
            "debug"      : self._on_debug,
        }

    def apply(self, event: dict[str, Any]) -> None:
        """Update the model with one event. Unknown event types are ignored."""
        self.version += 1
        handler       = self._handlers.get(event["type"])
        if handler is not None:
            handler(event)

    def tasks(self) -> Iterator[TaskGroup]:
        """Yield every task of every play."""
        for play in self.plays:
            yield from play.tasks.values()

    # -- run and plays --------------------------------------------------------

    def _on_run_start(self, event: dict[str, Any]) -> None:
        self.start = event

    def _on_run_end(self, event: dict[str, Any]) -> None:
        self.outcome = event.get("outcome", "finished")
        self.ended   = event["t"]

    def _on_play_start(self, event: dict[str, Any]) -> None:
        self.plays.append(Play(
            id      = f"p{len(self.plays)}",
            name    = event.get("name", ""),
            hosts   = event.get("hosts", []),
            version = self.version,
            strategy = str(event.get("strategy", "")),
        ))

    def _on_notice(self, event: dict[str, Any]) -> None:
        if self.plays:
            self.plays[-1].notices.append(event.get("text", ""))
            self.plays[-1].version = self.version

    def _on_stats(self, event: dict[str, Any]) -> None:
        self.totals = event.get("totals", {})

    # -- tasks and results ----------------------------------------------------

    def _on_task(self, event: dict[str, Any]) -> None:
        self._tasks[event["uuid"]] = event

    def _on_host_start(self, event: dict[str, Any]) -> None:
        self._start_cell(event)

    def _on_host_result(self, event: dict[str, Any]) -> None:
        cell = self._cell_for(event)
        if cell is None:
            return
        cell.status    = event["status"]
        cell.ended     = event["t"]
        cell.delegated = event.get("delegated")
        cell.verbose   = event.get("verbose", False)
        cell.result    = event.get("result") or {"msg": event.get("withheld", "")}
        if not cell.items:
            self._note_output(cell, cell.result, cell.status, event["t"])
        self._touch(cell)
        del self._open[(cell.host, cell.uuid)]

    def _on_item_result(self, event: dict[str, Any]) -> None:
        cell = self._cell_for(event)
        if cell is None:
            return
        result = event.get("result") or {"msg": event.get("withheld", "")}
        cell.items.append({
            "label" : event.get("label"),
            "status": event["status"],
            "result": result,
        })
        self._note_output(cell, result, event["status"], event["t"])
        self._touch(cell)

    def _on_retry(self, event: dict[str, Any]) -> None:
        cell = self._cell_for(event)
        if cell is not None:
            cell.retries.append(event.get("left", 0))
            self._touch(cell)

    def _on_include(self, event: dict[str, Any]) -> None:
        for host in event.get("hosts", []):
            cell = self._latest_cell(host, event["uuid"])
            if cell is not None:
                cell.included.append(event.get("file", ""))
                self._touch(cell)

    def _on_debug(self, event: dict[str, Any]) -> None:
        cell = self._open.get((event["host"], event["uuid"]))
        if cell is not None:
            cell.debug.append(event.get("text", event.get("withheld", "")))
            self._touch(cell)

    # -- grouping -------------------------------------------------------------

    @staticmethod
    def _note_output(cell: Cell, result: dict[str, Any], status: str, time: float) -> None:
        line = output_line(result, status, cell.verbose)
        if line:
            cell.latest    = line
            cell.latest_at = time

    def _touch(self, cell: Cell) -> None:
        cell.version = self.version

    def _latest_cell(self, host: str, uuid: str) -> Cell | None:
        matches = [cell for cell in self.cells.values()
                   if cell.host == host and cell.uuid == uuid]
        return matches[-1] if matches else None

    def _cell_for(self, event: dict[str, Any]) -> Cell | None:
        cell = self._open.get((event["host"], event["uuid"]))
        return cell if cell is not None else self._start_cell(event)

    def _start_cell(self, event: dict[str, Any]) -> Cell | None:
        details = self._tasks.get(event["uuid"])
        if details is None or not self.plays:
            return None

        play = self.plays[-1]
        host = event["host"]
        task = self._group_for(play, host, details)
        cell = Cell(
            id      = f"{task.id}.{len(task.cells)}",
            task_id = task.id,
            host    = host,
            uuid    = event["uuid"],
            started = event["t"],
            version = self.version,
        )
        task.cells[host]                  = cell
        self.cells[cell.id]               = cell
        self._open[(host, event["uuid"])] = cell
        return cell

    def _group_for(self, play: Play, host: str, details: dict[str, Any]) -> TaskGroup:
        """Find the heading a host's task belongs under, creating it when necessary.

        Task UUIDs cannot be used: in free mode a dynamic include gives each host its own
        copies. A task's location, plus the includes and roles around it, is the same for
        every host. Handlers also carry the task they follow, because each flush point
        runs them afresh.
        """
        key = (details.get("path") or details["uuid"], details.get("name", ""),
               *details.get("chain", []))
        if details.get("handler"):
            key += ("after", play.last_main.get(host, ""))

        previous = play.last_task.get(host)
        task     = self._reusable_group(play, host, key, previous)
        if task is None:
            task = self._new_group(play, key, details)

        if previous is not None and play.order.connect(previous, task.id):
            play.version = self.version
        play.last_task[host] = task.id
        if not task.handler:
            play.last_main[host] = task.id
        return task

    def _reusable_group(
        self, play: Play, host: str, key: tuple[str, ...], previous: str | None,
    ) -> TaskGroup | None:
        for task_id in play.arrivals.get(key, []):
            if host in play.tasks[task_id].cells:
                continue
            if previous is not None and play.order.would_contradict(previous, task_id):
                continue
            return play.tasks[task_id]
        return None

    def _new_group(
        self, play: Play, key: tuple[str, ...], details: dict[str, Any],
    ) -> TaskGroup:
        task = TaskGroup(
            id      = f"{play.id}t{len(play.tasks)}",
            play_id = play.id,
            name    = details.get("name", ""),
            action  = details.get("action", ""),
            path    = details.get("path", ""),
            handler = details.get("handler", False),
            version = self.version,
        )
        play.tasks[task.id] = task
        play.order.add(task.id, task.path)
        play.arrivals.setdefault(key, []).append(task.id)
        play.version = self.version
        return task
