"""Shape a run's model into the JSON the web page consumes."""

# =============================================================================
# Imports
# =============================================================================

import json
import time

from typing import Any

from ansible_log_viewer.model import Cell, Play, RunModel, TaskGroup, summarize
from ansible_log_viewer.runs  import Run


# =============================================================================
# Helpers
# =============================================================================

def play_view(play: Play) -> dict[str, Any]:
    """Return a play without its tasks."""
    return {
        "id"     : play.id,
        "name"   : play.name,
        "hosts"  : play.hosts,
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


def search_view(model: RunModel, query: str) -> list[str]:
    """Return the identifiers of results containing the query."""
    wanted = query.lower()
    return [cell.id
            for task in model.tasks()
            for cell in task.cells.values()
            if wanted in searchable_text(cell, task)]
