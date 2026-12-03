"""What the Home page shows: runs going on now and how far they are, runs that need someone to
look at them, the latest finished runs, and whether the config has problems.

It works from run descriptions the person may already see, and opens only the runs still going,
whose models are kept up to date anyway, so it stays cheap however many runs are recorded.
"""

# =============================================================================
# Imports
# =============================================================================

from typing import Any

from ansible_log_viewer.model import RUNNING, RunModel
from ansible_log_viewer.runs  import INTERRUPTED, RunStore


# =============================================================================
# Constants
# =============================================================================

RUNNING_LIMIT   = 12
HISTORY_DAYS    = 14
HISTORY_LIMIT   = 2000
FINISHED_LIMIT  = 12
NEEDS_YOU_LIMIT = 12
NEEDS_YOU_HOURS = 24
TROUBLE         = frozenset({"failed", "unreachable"})


# =============================================================================
# Helpers
# =============================================================================

def progress_of(model: RunModel) -> dict[str, Any]:
    """A run still going, in a few numbers: its hosts, how many are busy or in trouble, how many
    tasks it has reached, and the task most recently started."""
    hosts   = list(dict.fromkeys(host for play in model.plays for host in play.hosts))
    cells   = list(model.cells.values())
    busy    = {cell.host for cell in cells if cell.status == RUNNING}
    trouble = {cell.host for cell in cells if cell.status in TROUBLE}
    names   = {task.id: task.name for task in model.tasks()}
    latest  = max(cells, key=lambda cell: cell.started, default=None)
    return {
        "hosts"  : len(hosts),
        "busy"   : len(busy),
        "trouble": len(trouble),
        "tasks"  : len(names),
        "task"   : names.get(latest.task_id, "") if latest is not None else "",
    }


def needs_looking_at(run: dict[str, Any], now: float) -> bool:
    """A recent run that ended with hosts in trouble, or stopped without finishing."""
    recent = (run.get("ended") or run.get("started") or 0) >= now - NEEDS_YOU_HOURS * 3600
    return recent and (bool(run.get("trouble")) or run["outcome"] == INTERRUPTED)


# =============================================================================
# Core Logic
# =============================================================================

def home_view(runs: list[dict[str, Any]], store: RunStore, config_problems: int,
              now: float) -> dict[str, Any]:
    """The Home page's sections, from the runs a person may see (newest first)."""
    running = []
    for described in [run for run in runs if run["outcome"] == RUNNING][:RUNNING_LIMIT]:
        run = store.get(described["id"])
        if run is None:
            continue
        with run.lock:
            run.refresh()
            running.append({**described, **progress_of(run.model)})

    finished  = [run for run in runs if run["outcome"] != RUNNING]
    # The last two weeks per project: when each run started and how it went, for the page to
    # sort into the viewer's own days.
    history: dict[str, dict[str, Any]] = {}
    for item in runs:
        if not item.get("project") or now - (item.get("started") or 0) > HISTORY_DAYS * 86400:
            continue
        name  = item.get("project_name") or item["project"]
        entry = history.setdefault(item["project"],
                                   {"project": item["project"], "name": name, "runs": []})
        if len(entry["runs"]) < HISTORY_LIMIT:
            went = "running" if item["outcome"] == RUNNING else \
                "failed" if item["outcome"] != "finished" or item.get("trouble") else "ok"
            entry["runs"].append([item["started"], went])
    needs_you = [run for run in finished if needs_looking_at(run, now)]
    return {
        "running"        : running,
        "needs_you"      : needs_you[:NEEDS_YOU_LIMIT],
        "finished"       : finished[:FINISHED_LIMIT],
        "config_problems": config_problems,
        "history"        : sorted(history.values(), key=lambda item: item["name"].lower()),
        "now"            : now,
    }
