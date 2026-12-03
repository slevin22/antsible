"""Text with {{ }} in it, filled from what a workflow knows: its answers (``workflow.name``) and
its steps (``steps.name.state``), and in notifications the run's own facts.

Each {{ }} holds one expression, read by the same safe evaluator as conditions: names, fields,
comparisons and a few filters, never calls into Python or the server.
"""

# =============================================================================
# Imports
# =============================================================================

import datetime
import re

from typing import Any

from ansible_log_viewer.conditions import ConditionFailed, evaluate


# =============================================================================
# Constants
# =============================================================================

PLACE  = re.compile(r"\{\{\s*(.+?)\s*\}\}")
DOTTED = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*")


# =============================================================================
# Core Logic
# =============================================================================

def _named(name: str, context: dict[str, Any]) -> Any:
    """A plain dotted name's value; a name that is not there is an error, never empty."""
    place: Any = context
    for part in name.split("."):
        if not isinstance(place, dict) or part not in place:
            raise ConditionFailed(f"Nothing is called {name} here.")
        place = place[part]
    return place


def render(text: str, context: dict[str, Any]) -> str:
    """``text`` with each {{ expression }} replaced by its value. Raises ConditionFailed, naming
    the expression, when one cannot be read; a plain name that does not exist (a typo, say) is
    an error rather than nothing."""
    def value(found: re.Match[str]) -> str:
        expression = found.group(1)
        result = (_named(expression, context) if DOTTED.fullmatch(expression)
                  else evaluate(expression, context))
        if isinstance(result, list):
            return ",".join(map(str, result))
        return "" if result is None else str(result)
    return PLACE.sub(value, text)


def render_value(value: Any, context: dict[str, Any]) -> Any:
    """A JSON-like value with every string in it rendered."""
    if isinstance(value, str):
        return render(value, context)
    if isinstance(value, dict):
        return {key: render_value(item, context) for key, item in value.items()}
    if isinstance(value, list):
        return [render_value(item, context) for item in value]
    return value


def now_facts() -> dict[str, str]:
    """What {{ now.* }} reads: the server's date and time when the text is filled in."""
    moment = datetime.datetime.now().astimezone()
    return {"date": moment.strftime("%Y-%m-%d"), "time": moment.strftime("%H:%M"),
            "weekday": moment.strftime("%A"), "iso": moment.isoformat(timespec="seconds")}


def launch_context(template: str, project: str, answers: dict[str, Any],
                   who: str) -> dict[str, Any]:
    """What {{ }} reads in a template's launch values: its survey answers (never passwords;
    the caller leaves them out), the time, the template, the project and who launched."""
    return {"survey": dict(answers), "now": now_facts(), "template": {"name": template},
            "project": {"name": project}, "who": who}


def fill_answers(answers: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    """Saved survey answers (a schedule's, say) with {{ }} filled in their text; the caller checks
    the result as it would typed answers. Raises ConditionFailed when one cannot be read."""
    return {name: render(value, context) if isinstance(value, str) else value
            for name, value in answers.items()}


def names_of(context: dict[str, Any], prefix: str = "") -> list[str]:
    """Every name {{ }} can read in a context, as a person would write it."""
    found: list[str] = []
    for key, value in context.items():
        name = f"{prefix}{key}"
        if isinstance(value, dict) and value:
            found += names_of(value, f"{name}.")
        else:
            found.append(name)
    return found


__all__ = ["ConditionFailed", "launch_context", "names_of", "now_facts", "render",
           "render_value"]
