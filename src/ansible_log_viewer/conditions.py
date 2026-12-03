"""Conditions and switches in workflows: small expressions, written as Ansible writes ``when``.

Expressions run in Jinja's immutable sandbox (Jinja comes with ansible-core), see only the
workflow's answers and its steps' outcomes, and cannot change anything or reach Python objects.
``{{ }}`` around an expression is allowed and ignored, so both ``workflow.env == "prod"`` and
``{{ workflow.env == "prod" }}`` work.
"""

# =============================================================================
# Imports
# =============================================================================

import re

from typing import Any

from jinja2         import TemplateError
from jinja2.sandbox import ImmutableSandboxedEnvironment


# =============================================================================
# Constants
# =============================================================================

MAX_EXPRESSION = 500
BRACES         = re.compile(r"^\s*\{\{(.*)\}\}\s*$", re.DOTALL)

_ENVIRONMENT = ImmutableSandboxedEnvironment(autoescape=False)


# =============================================================================
# Types
# =============================================================================

class ConditionFailed(Exception):
    """An expression could not be worked out. The message is safe to show."""


# =============================================================================
# Helpers
# =============================================================================

def _bare(expression: str) -> str:
    found = BRACES.match(expression)
    return found.group(1).strip() if found else expression.strip()


# =============================================================================
# Core Logic
# =============================================================================

def expression_problem(expression: str) -> str | None:
    """Why an expression cannot be read, or ``None`` when it can."""
    if len(expression) > MAX_EXPRESSION:
        return f"This expression is longer than {MAX_EXPRESSION} characters."
    try:
        _ENVIRONMENT.compile_expression(_bare(expression))
    except TemplateError as error:
        return f"This expression cannot be read: {error.message or error}."
    return None


def evaluate(expression: str, context: dict[str, Any]) -> Any:
    """Work out an expression with ``context`` as its only names."""
    try:
        compiled = _ENVIRONMENT.compile_expression(_bare(expression), undefined_to_none=True)
        return compiled(**context)
    except (TemplateError, TypeError, ValueError, ArithmeticError) as error:
        raise ConditionFailed(f"“{expression}” could not be worked out: {error}") from error


def is_true(expression: str, context: dict[str, Any]) -> bool:
    """Whether a condition holds. Text is true unless empty, "false", "no", "off" or "0"."""
    value = evaluate(expression, context)
    if isinstance(value, str):
        return value.strip().lower() not in ("", "false", "no", "off", "0")
    return bool(value)
