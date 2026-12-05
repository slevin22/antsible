"""Shape a run's model into the JSON the web page consumes."""

# =============================================================================
# Imports
# =============================================================================

import json
import time
import weakref

from typing import Any

from antsible.search import search
from antsible.log_writer import ARRIVAL_ORDER, LogGroup, log_groups
from antsible.run_model  import Cell, Play, RunModel, TaskGroup, summarize
from antsible.runs       import Run


# =============================================================================
# Constants
# =============================================================================

# A longer line is cut in the log pane. Its result still holds all of it.
MAX_LINE = 2000


# =============================================================================
# Helpers
# =============================================================================

def play_view(play: Play) -> dict[str, Any]:
    """Return a play without its tasks."""
    return {
        "id"     : play.id,
        "name"   : play.name,
        "hosts"  : play.hosts,
        "strategy": play.strategy,
        "notices": play.notices,
        "order"  : play.order.sorted(),
    }


def task_view(task: TaskGroup) -> dict[str, Any]:
    """Return a task without its results."""
    return {
        "id"     : task.id,
        "play"   : task.play_id,
        "name"   : task.name,
        "action" : task.action,
        "path"   : task.path,
        "handler": task.handler,
    }


def cell_view(cell: Cell) -> dict[str, Any]:
    """Return the part of a result needed to draw its row."""
    return {
        "id"     : cell.id,
        "task"   : cell.task_id,
        "host"   : cell.host,
        "status" : cell.status,
        "started": cell.started,
        "ended"  : cell.ended,
        "items"  : len(cell.items),
        "retries": len(cell.retries),
        "summary" : summarize(cell.result),
        "latest"  : cell.latest,
        "latestAt": cell.latest_at,
    }


def group_view(group: LogGroup) -> dict[str, Any]:
    """Return one log group; a line is [text, kind, cell, status, output] to keep it
    small."""
    return {
        "id"   : group.id,
        "task" : group.task,
        "lines": [[line.text[:MAX_LINE], line.kind, line.cell, line.status, line.output]
                  for line in group.lines if line.kind != "blank"],
    }


def searchable_text(cell: Cell, task: TaskGroup) -> str:
    """Return everything about a result that a search should look through."""
    parts = [task.name, cell.host, cell.result, cell.items, cell.debug]
    return json.dumps(parts, ensure_ascii=False).lower()


# =============================================================================
# Core Logic
# =============================================================================

def state_view(run: Run, since: int) -> dict[str, Any]:
    """Return everything that changed after the given model version."""
    model = run.model
    return {
        "version": model.version,
        "now"    : time.time(),
        "run"    : {
            "playbook": model.start.get("playbook", ""),
            "ansible" : model.start.get("ansible", ""),
            "started" : model.start.get("t"),
            "ended"   : model.ended,
            "outcome" : run.outcome(),
            "totals"  : model.totals,
        },
        "plays": [play_view(play) for play in model.plays          if play.version > since],
        "tasks": [task_view(task) for task in model.tasks()        if task.version > since],
        "cells": [cell_view(cell) for cell in model.cells.values() if cell.version > since],
    }


def detail_view(model: RunModel, cell_id: str) -> dict[str, Any] | None:
    """Return everything known about one result."""
    cell = model.cells.get(cell_id)
    if cell is None:
        return None
    return {
        **cell_view(cell),
        "delegated": cell.delegated,
        "result"   : cell.result,
        "loop"     : cell.items,
        "debug"    : cell.debug,
        "included" : cell.included,
    }


# Each run's log as last built, in each order, with the run's version then: polled every
# second while a run goes, it is built again only when the run has changed.
_BUILT: "weakref.WeakKeyDictionary[RunModel, dict[str, tuple[int, Any]]]" = \
    weakref.WeakKeyDictionary()


def _groups_of(model: RunModel, order: str) -> Any:
    kept = _BUILT.setdefault(model, {})
    found = kept.get(order)
    if found is None or found[0] != model.version:
        found = (model.version, log_groups(model, order))
        kept[order] = found
    return found[1]


def log_view(model: RunModel, order: str, since: int) -> dict[str, Any]:
    """Return the log in an order, with only the groups that changed after a version.

    Groups in arrival order shift as results come in, so any change sends all of them. A
    page that already has the latest version is answered without building anything again.
    """
    groups = _groups_of(model, order)
    if model.version <= since:
        return {"version": model.version, "order": [group.id for group in groups],
                "groups": []}
    if order == ARRIVAL_ORDER:
        changed = groups if model.version > since else []
    else:
        changed = [group for group in groups if group.version > since]
    return {
        "version": model.version,
        "order"  : [group.id for group in groups],
        "groups" : [group_view(group) for group in changed],
    }


def searchable(model: RunModel) -> list[tuple[str, str]]:
    """Each result's identifier and the text a search looks in."""
    return [(cell.id, searchable_text(cell, task))
            for task in model.tasks()
            for cell in task.cells.values()]


def search_view(model: RunModel, query: str, regex: bool = False) -> list[str]:
    """Return the identifiers of results matching the query (search.py: words and wildcards,
    or a regular expression, run apart from the server)."""
    return search(searchable(model), query, regex)
