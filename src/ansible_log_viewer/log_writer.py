"""Write a run as plain text in Ansible's own output format."""

# =============================================================================
# Imports
# =============================================================================

import itertools
import json
import os
import tempfile

from pathlib import Path
from typing  import Any

from ansible_log_viewer.events import LOG_FILE, PRIVATE_FILE, EventReader
from ansible_log_viewer.model  import RUNNING, Cell, Play, RunModel, TaskGroup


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
# Helpers
# =============================================================================

def banner(text: str) -> str:
    """Return a heading padded with asterisks as Ansible prints it."""
    stars = max(BANNER_WIDTH - len(text), MINIMUM_STARS)
    return f"\n{text} {'*' * stars}"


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


def diff_lines(result: dict[str, Any]) -> list[str]:
    """Return any diff in a result as text lines."""
    diffs = result.get("diff") or []
    lines = []
    for diff in diffs if isinstance(diffs, list) else [diffs]:
        if not isinstance(diff, dict):
            continue
        if "prepared" in diff:
            lines.append(str(diff["prepared"]).rstrip())
        elif "before" in diff and "after" in diff and diff["before"] != diff["after"]:
            lines += [f"--- before: {diff.get('before_header', '')}".rstrip(),
                      f"+++ after: {diff.get('after_header', '')}".rstrip()]
            lines += [f"-{line}" for line in str(diff["before"]).splitlines()]
            lines += [f"+{line}" for line in str(diff["after"]).splitlines()]
    return lines


# =============================================================================
# Core Logic
# =============================================================================

def item_lines(cell: Cell, label: str) -> list[str]:
    """Return the lines for each loop iteration."""
    lines = []
    for item in cell.items:
        suffix = f"(item={item['label']})"
        lines += diff_lines(item["result"])
        if item["status"] == "failed":
            lines.append(f"failed: {label} {suffix} => {dump(item['result'])}")
        elif item["status"] == "skipped":
            lines.append(f"skipping: {label} => {suffix}")
        else:
            lines.append(f"{item['status']}: {label} => {suffix}")
    return lines


def outcome_lines(cell: Cell, label: str) -> list[str]:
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


def cell_lines(cell: Cell, task: TaskGroup) -> list[str]:
    """Return every line one host contributes to a task."""
    label = host_label(cell)
    lines = [f"FAILED - RETRYING: {label}: {task.name} ({left} retries left)."
             for left in cell.retries]
    lines += item_lines(cell, label)
    if not cell.items:
        lines += diff_lines(cell.result)

    is_include = task.action.rpartition(".")[2] in INCLUDE_ACTIONS
    if not (is_include and cell.status == "ok"):
        lines += outcome_lines(cell, label)
    return lines


def include_lines(cells: list[Cell]) -> list[str]:
    """Return one line per included file, naming every host that included it."""
    hosts: dict[str, list[str]] = {}
    for cell in cells:
        for file_name in cell.included:
            hosts.setdefault(file_name, []).append(cell.host)
    return [f"included: {name} for {', '.join(names)}" for name, names in hosts.items()]


def task_lines(task: TaskGroup, cells: list[Cell]) -> list[str]:
    """Return a task's heading and the given results."""
    kind  = "RUNNING HANDLER" if task.handler else "TASK"
    lines = [banner(f"{kind} [{task.name}]")]
    for cell in cells:
        lines += cell_lines(cell, task)
    return lines + include_lines(cells)


def playbook_order_lines(play: Play) -> list[str]:
    """Return a play's tasks in playbook order, each once, with hosts in inventory order."""
    lines: list[str] = []
    for task in play.ordered_tasks():
        lines += task_lines(task, play.ordered_cells(task))
    return lines


def arrival_order_lines(play: Play) -> list[str]:
    """Return a play's results in the order they finished, unfinished ones last."""
    cells = [cell for task in play.tasks.values() for cell in task.cells.values()]
    cells.sort(key=lambda cell: (cell.ended is None, cell.ended or cell.started))

    lines: list[str] = []
    for task_id, group in itertools.groupby(cells, key=lambda cell: cell.task_id):
        lines += task_lines(play.tasks[task_id], list(group))
    return lines


def recap_lines(totals: dict[str, dict[str, int]]) -> list[str]:
    """Return the closing recap."""
    lines = [banner("PLAY RECAP")]
    for host, counts in totals.items():
        columns = "    ".join(f"{name}={counts.get(source, 0):<4}"
                              for name, source in RECAP_FIELDS.items())
        lines.append(f"{host:<26} : {columns}".rstrip())
    return lines


def render(model: RunModel, order: str = PLAYBOOK_ORDER) -> str:
    """Return the whole run as text, with secrets already masked when it was recorded."""
    play_lines = arrival_order_lines if order == ARRIVAL_ORDER else playbook_order_lines
    lines: list[str] = []
    for play in model.plays:
        lines.append(banner(f"PLAY [{play.name}]"))
        lines += play_lines(play)
        lines += play.notices

    if model.totals:
        lines += recap_lines(model.totals)
    if model.outcome != "finished":
        state  = "not finished" if model.outcome == RUNNING else model.outcome
        lines += ["", f"[run {state}; this log covers everything up to that point]"]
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
