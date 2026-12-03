"""Text with {{ }} in it, filled from what a workflow knows: its answers (``workflow.name``) and
its steps (``steps.name.state``), and in notifications the run's own facts.

Each {{ }} holds one expression, read by the same safe evaluator as conditions: names, fields,
comparisons and a few filters, never calls into Python or the server.
"""

# =============================================================================
# Imports
# =============================================================================

import re

from typing import Any

from ansible_log_viewer.conditions import ConditionFailed, evaluate


# =============================================================================
# Constants
# =============================================================================

PLACE = re.compile(r"\{\{\s*(.+?)\s*\}\}")


# =============================================================================
# Core Logic
# =============================================================================

def render(text: str, context: dict[str, Any]) -> str:
    """``text`` with each {{ expression }} replaced by its value. Raises ConditionFailed, naming
    the expression, when one cannot be read."""
    def value(found: re.Match[str]) -> str:
        result = evaluate(found.group(1), context)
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


__all__ = ["ConditionFailed", "render", "render_value"]
