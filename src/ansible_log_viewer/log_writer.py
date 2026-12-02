"""Write a run as plain text in Ansible's own output format."""

# =============================================================================
# Imports
# =============================================================================

import itertools
import json
import os
import tempfile

from dataclasses import dataclass, replace
from pathlib     import Path
from typing      import Any

from ansible_log_viewer.events import LOG_FILE, PRIVATE_FILE, EventReader
from ansible_log_viewer.model  import RUNNING, Cell, Play, RunModel, TaskGroup, output_line


# =============================================================================
# Constants
# =============================================================================

# Playbook order reads as a normal linear run would. Arrival order is what Ansible itself
# prints: results as they finish, with a heading each time the task changes.
PLAYBOOK_ORDER = "playbook"
ARRIVAL_ORDER  = "arrival"
LOG_ORDERS     = (PLAYBOOK_ORDER, ARRIVAL_ORDER)

BANNER_WIDTH  = 79
MINIMUM_STARS = 3
RECAP_FIELDS  = {
    "ok"         : "ok",
    "changed"    : "changed",
    "unreachable": "unreachable",
    "failed"     : "failures",
    "skipped"    : "skipped",
    "rescued"    : "rescued",
    "ignored"    : "ignored",
}
HIDDEN_FIELDS   = frozenset({"invocation", "diff", "exception", "warnings", "deprecations"})
INCLUDE_ACTIONS = frozenset({"include_tasks", "include_role", "import_tasks", "import_role"})


# =============================================================================
# Types
# =============================================================================

@dataclass(frozen=True)
class LogLine:
    """One line of the log, and the result it came from when there is one.

    ``output`` is what the result printed, for showing beside a line that leaves it out. It is
    not part of the log's text.
    """

    text  : str
    kind  : str        = "line"
    cell  : str | None = None
    status: str | None = None
    output: str        = ""


@dataclass(frozen=True)
class LogGroup:
    """A heading and the lines beneath it. ``version`` is the model version it last changed."""

    id     : str
    lines  : list[LogLine]
    task   : str | None = None
    version: int        = 0


# =============================================================================
# Helpers
# =============================================================================

def heading(text: str) -> list[LogLine]:
    """Return a blank line and a heading padded with asterisks as Ansible prints it."""
    stars = max(BANNER_WIDTH - len(text), MINIMUM_STARS)
    return [LogLine("", "blank"), LogLine(f"{text} {'*' * stars}", "heading")]


def dump(result: dict[str, Any]) -> str:
    """Return the part of a result Ansible shows at normal verbosity."""
    shown = {key: value for key, value in result.items()
             if key not in HIDDEN_FIELDS and not key.startswith("_ansible_")}
    return json.dumps(shown, ensure_ascii=False, sort_keys=True)


def host_label(cell: Cell) -> str:
    """Return the host name, with the delegate when there is one."""
    if cell.delegated and cell.delegated != cell.host:
        return f"[{cell.host} -> {cell.delegated}]"
    return f"[{cell.host}]"


def diff_text(result: dict[str, Any]) -> list[str]:
    """Return any diff in a result as text lines."""
    diffs = result.get("diff") or []
    lines: list[str] = []
    for diff in diffs if isinstance(diffs, list) else [diffs]:
        if not isinstance(diff, dict):
            continue
        if "prepared" in diff:
            lines += str(diff["prepared"]).rstrip().splitlines()
        elif "before" in diff and "after" in diff and diff["before"] != diff["after"]:
            lines += [f"--- before: {diff.get('before_header', '')}".rstrip(),
                      f"+++ after: {diff.get('after_header', '')}".rstrip()]
            lines += [f"-{line}" for line in str(diff["before"]).splitlines()]
            lines += [f"+{line}" for line in str(diff["after"]).splitlines()]
    return lines


# =============================================================================
# Results
# =============================================================================

def with_output(text: str, status: str, output: str) -> LogLine:
    """Return a line for a result, with its output when the line does not already show it."""
    return LogLine(text, status=status, output="" if " => {" in text else output)


def item_lines(cell: Cell, label: str) -> list[LogLine]:
    """Return the lines for each loop iteration."""
    lines = []
    for item in cell.items:
        suffix = f"(item={item['label']})"
        lines += [LogLine(text) for text in diff_text(item["result"])]
        if item["status"] == "failed":
            text = f"failed: {label} {suffix} => {dump(item['result'])}"
        elif item["status"] == "skipped":
            text = f"skipping: {label} => {suffix}"
        else:
            text = f"{item['status']}: {label} => {suffix}"
        lines.append(with_output(text, item["status"], output_line(item["result"], item["status"])))
    return lines


def outcome_text(cell: Cell, label: str) -> list[str]:
    """Return the line for the result as a whole."""
    if cell.status == RUNNING:
        return [f"unfinished: {label}"]
    if cell.status == "unreachable":
        return [f"fatal: {label}: UNREACHABLE! => {dump(cell.result)}"]
    if cell.status in ("failed", "ignored"):
        line = f"fatal: {label}: FAILED! => {dump(cell.result)}"
        return [line, "...ignoring"] if cell.status == "ignored" else [line]
    if cell.items:
        return []
    if cell.status == "skipped":
        return [f"skipping: {label}"]

    detail = f" => {dump(cell.result)}" if cell.verbose else ""
    return [f"{cell.status}: {label}{detail}"]


def cell_lines(cell: Cell, task: TaskGroup) -> list[LogLine]:
    """Return every line one host contributes to a task."""
    label = host_label(cell)
    lines = [LogLine(f"FAILED - RETRYING: {label}: {task.name} ({left} retries left).")
             for left in cell.retries]
    lines += item_lines(cell, label)
    if not cell.items:
        lines += [LogLine(text) for text in diff_text(cell.result)]

    is_include = task.action.rpartition(".")[2] in INCLUDE_ACTIONS
    if not (is_include and cell.status == "ok"):
        lines += [with_output(text, cell.status, cell.latest) for text in outcome_text(cell, label)]
    return [replace(line, cell=cell.id) for line in lines]


def include_lines(cells: list[Cell]) -> list[LogLine]:
    """Return one line per included file, naming every host that included it."""
    found: dict[str, list[Cell]] = {}
    for cell in cells:
        for file_name in cell.included:
            found.setdefault(file_name, []).append(cell)
    return [LogLine(f"included: {name} for {', '.join(cell.host for cell in including)}",
                    cell=including[0].id, status="ok")
            for name, including in found.items()]


# =============================================================================
# Groups
# =============================================================================

def task_group(task: TaskGroup, cells: list[Cell], group_id: str) -> LogGroup:
    """Return a task's heading and the given results."""
    kind  = "RUNNING HANDLER" if task.handler else "TASK"
    lines = heading(f"{kind} [{task.name}]")
    for cell in cells:
        lines += cell_lines(cell, task)
    lines  += include_lines(cells)
    version = max([task.version, *(cell.version for cell in cells)])
    return LogGroup(group_id, lines, task.id, version)


def playbook_order_groups(play: Play) -> list[LogGroup]:
    """Return a play's tasks in playbook order, each once, with hosts in inventory order."""
    return [task_group(task, play.ordered_cells(task), task.id) for task in play.ordered_tasks()]


def arrival_order_groups(play: Play) -> list[LogGroup]:
    """Return a play's results in the order they finished, unfinished ones last."""
    cells = [cell for task in play.tasks.values() for cell in task.cells.values()]
    cells.sort(key=lambda cell: (cell.ended is None, cell.ended or cell.started))
    runs  = itertools.groupby(cells, key=lambda cell: cell.task_id)
    return [task_group(play.tasks[task_id], list(group), f"{play.id}a{index}")
            for index, (task_id, group) in enumerate(runs)]


def recap_lines(totals: dict[str, dict[str, int]]) -> list[LogLine]:
    """Return the closing recap."""
    lines = heading("PLAY RECAP")
    for host, counts in totals.items():
        columns = "    ".join(f"{name}={counts.get(source, 0):<4}"
                              for name, source in RECAP_FIELDS.items())
        lines.append(LogLine(f"{host:<26} : {columns}".rstrip(), "note"))
    return lines


def ending_lines(model: RunModel) -> list[LogLine]:
    """Return what follows the last play."""
    lines = recap_lines(model.totals) if model.totals else []
    if model.outcome != "finished":
        state  = "not finished" if model.outcome == RUNNING else model.outcome
        lines += [LogLine("", "blank"),
                  LogLine(f"[run {state}; this log covers everything up to that point]", "note")]
    return lines


def log_groups(model: RunModel, order: str = PLAYBOOK_ORDER) -> list[LogGroup]:
    """Return the whole run as groups, with secrets already masked when it was recorded."""
    make   = arrival_order_groups if order == ARRIVAL_ORDER else playbook_order_groups
    groups = []
    for play in model.plays:
        groups.append(LogGroup(play.id, heading(f"PLAY [{play.name}]"), version=play.version))
        groups += make(play)
        if play.notices:
            notices = [LogLine(text, "note") for text in play.notices]
            groups.append(LogGroup(f"{play.id}n", notices, version=play.version))
    groups.append(LogGroup("end", ending_lines(model), version=model.version))
    return groups


# =============================================================================
# Core Logic
# =============================================================================

def render(model: RunModel, order: str = PLAYBOOK_ORDER) -> str:
    """Return the whole run as text."""
    lines = [line.text for group in log_groups(model, order) for line in group.lines]
    return "\n".join(lines).lstrip("\n") + "\n"


def write_ordered_log(run_dir: Path) -> Path:
    """Write a run's ordered log beside its events, replacing any earlier one."""
    model = RunModel()
    for event in EventReader(run_dir).read_new():
        model.apply(event)

    handle, temporary = tempfile.mkstemp(dir=run_dir, prefix=f".{LOG_FILE}.")
    with os.fdopen(handle, "w", encoding="utf-8") as stream:
        stream.write(render(model))
    os.chmod(temporary, PRIVATE_FILE)

    target = run_dir / LOG_FILE
    os.replace(temporary, target)
    return target
