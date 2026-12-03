"""Conditions and switches in workflows: small expressions, written as Ansible writes ``when``.

Expressions run in Jinja's immutable sandbox (Jinja comes with ansible-core), see only the
workflow's answers and its steps' outcomes, and cannot change anything or reach Python objects.
Anyone in an organization can have one worked out (the {{ }} preview), so the sandbox is also
capped in size: no huge number (``**``, ``*``), text or list (``*``, ``%``, widths given to
filters and methods), and no ``lipsum``. The expression itself is at most 500 characters.
``{{ }}`` around an expression is allowed and ignored, so both ``workflow.env == "prod"`` and
``{{ workflow.env == "prod" }}`` work.
"""

# =============================================================================
# Imports
# =============================================================================

import functools
import re

from collections.abc import Callable, Sized
from typing          import Any

from jinja2         import TemplateError, TemplateSyntaxError
from jinja2.sandbox import ImmutableSandboxedEnvironment, SecurityError
from jinja2.utils   import _PassArg


# =============================================================================
# Constants
# =============================================================================

MAX_EXPRESSION = 500
BRACES         = re.compile(r"^\s*\{\{(.*)\}\}\s*$", re.DOTALL)

# What one expression may build: characters of text, items of a list, bits of a whole number.
# A width or count given to a filter or method may not be larger than the text cap either.
MAX_TEXT  = 10_000
MAX_ITEMS = 1_000
MAX_BITS  = 4_096
# A width in a format string ("%999999999s", "{:>999999999}"): five digits or more.
WIDE      = re.compile(r"\d{5,}")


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


def _too_big(what: str) -> SecurityError:
    return SecurityError(f"it would build {what} larger than an expression may")


def _check_size(value: Any) -> Any:
    """``value``, when it is no larger than an expression may build."""
    if isinstance(value, (str, bytes)) and len(value) > MAX_TEXT:
        raise _too_big("text")
    if isinstance(value, (list, tuple, dict, set, frozenset, range)) and len(value) > MAX_ITEMS:
        raise _too_big("a list")
    if isinstance(value, int) and not isinstance(value, bool) and value.bit_length() > MAX_BITS:
        raise _too_big("a number")
    return value


def _check_counts(values: Any) -> None:
    """Widths and counts given to a filter or method (center(10**9), slice(10**9))."""
    for value in values:
        if isinstance(value, int) and not isinstance(value, bool) and abs(value) > MAX_TEXT:
            raise _too_big("text or a list")


def _check_format(text: Any) -> None:
    if isinstance(text, str) and WIDE.search(text):
        raise _too_big("text")


def _length(value: Any) -> int:
    return len(value) if isinstance(value, Sized) else 0


def _capped_filter(function: Callable[..., Any]) -> Callable[..., Any]:
    """A filter that refuses huge widths and counts, and huge results."""
    skip = 2 if _PassArg.from_obj(function) is not None else 1

    @functools.wraps(function)
    def capped(*args: Any, **kwargs: Any) -> Any:
        _check_counts([*args[skip:], *kwargs.values()])
        if function.__name__ == "do_format" and len(args) >= skip:
            _check_format(args[skip - 1])
        return _check_size(function(*args, **kwargs))
    return capped


class _Capped(ImmutableSandboxedEnvironment):
    """Jinja's immutable sandbox, which also refuses to build anything huge."""

    intercepted_binops = frozenset({"**", "*", "%"})

    def __init__(self) -> None:
        super().__init__(autoescape=False)
        self.globals.pop("lipsum", None)
        self.filters = {name: _capped_filter(function) for name, function in self.filters.items()}

    def call_binop(self, context: Any, operator: str, left: Any, right: Any) -> Any:
        numbers = all(isinstance(side, int) and not isinstance(side, bool)
                      for side in (left, right))
        if operator == "**" and numbers and right > 0 and abs(left) > 1 \
                and right * max(abs(left).bit_length() - 1, 1) > MAX_BITS:
            raise _too_big("a number")
        if operator == "*" and not numbers:
            count  = next((side for side in (left, right) if isinstance(side, int)), 1)
            filled = max(_length(left), _length(right))
            if isinstance(count, int) and count * filled > max(MAX_TEXT, MAX_ITEMS):
                raise _too_big("text or a list")
        if operator == "%":
            _check_format(left)
        return _check_size(super().call_binop(context, operator, left, right))

    # Jinja's own parameter names, so a keyword argument cannot clash with them.
    def call(__self, __context: Any, __obj: Any, *args: Any, **kwargs: Any) -> Any:
        _check_counts([*args, *kwargs.values()])
        if getattr(__obj, "__name__", "") in ("format", "format_map"):
            _check_format(getattr(__obj, "__self__", None))
        return _check_size(super().call(__context, __obj, *args, **kwargs))


_ENVIRONMENT = _Capped()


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
    if len(expression) > MAX_EXPRESSION:
        raise ConditionFailed(f"This expression is longer than {MAX_EXPRESSION} characters.")
    try:
        compiled = _ENVIRONMENT.compile_expression(_bare(expression), undefined_to_none=True)
    except TemplateSyntaxError as error:
        # About the expression as written, never about the values it reads.
        raise ConditionFailed(f"“{expression}” cannot be read: {error.message or error}.") \
            from error
    try:
        return compiled(**context)
    except SecurityError as error:
        raise ConditionFailed(f"“{expression}” could not be worked out: {error}.") from error
    except (TemplateError, TypeError, ValueError, ArithmeticError) as error:
        # Jinja's own words can quote the values the expression read (a filter named after
        # one, say), so only the kind of trouble is said.
        raise ConditionFailed(f"“{expression}” could not be worked out "
                              f"({type(error).__name__}).") from error


def is_true(expression: str, context: dict[str, Any]) -> bool:
    """Whether a condition holds. Text is true unless empty, "false", "no", "off" or "0"."""
    value = evaluate(expression, context)
    if isinstance(value, str):
        return value.strip().lower() not in ("", "false", "no", "off", "0")
    return bool(value)
