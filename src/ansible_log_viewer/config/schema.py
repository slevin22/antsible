"""Describe the shape a config file must have, and list where a file differs from it.

Each kind of file has a spec built from a few small parts. Checking never raises: it returns
every problem found, each with the place in the file it concerns, so the Config page can show
them all at once beside their lines.
"""

# =============================================================================
# Imports
# =============================================================================

import difflib
import re

from collections.abc import Callable
from dataclasses     import dataclass, field
from typing          import Any

from ansible_log_viewer.config.yaml_lines import Path


# =============================================================================
# Constants
# =============================================================================

MAX_TEXT_LENGTH = 2000
MAX_LIST_LENGTH = 500


# =============================================================================
# Types
# =============================================================================

@dataclass(frozen=True)
class Problem:
    """One way a value differs from its spec, and where."""

    path   : Path
    message: str


class Spec:
    """A rule for one value. ``check`` returns the problems with it."""

    def check(self, value: Any, path: Path) -> list[Problem]:
        raise NotImplementedError

    def describe(self) -> str:
        raise NotImplementedError


@dataclass(frozen=True)
class Text(Spec):
    """Text, optionally matching a pattern explained in plain words."""

    pattern    : str | None = None
    explanation: str        = ""
    max_length : int        = MAX_TEXT_LENGTH

    def check(self, value: Any, path: Path) -> list[Problem]:
        if not isinstance(value, str):
            return [Problem(path, f"This should be {self.describe()}, not {kind_of(value)}.")]
        if len(value) > self.max_length:
            return [Problem(path, f"This is longer than {self.max_length} characters.")]
        if self.pattern is not None and not re.fullmatch(self.pattern, value):
            return [Problem(path, f"“{value}” is not {self.describe()}.")]
        return []

    def describe(self) -> str:
        return self.explanation or "text"


@dataclass(frozen=True)
class Flag(Spec):
    """True or false."""

    def check(self, value: Any, path: Path) -> list[Problem]:
        if isinstance(value, bool):
            return []
        return [Problem(path, f"This should be true or false, not {kind_of(value)}.")]

    def describe(self) -> str:
        return "true or false"


@dataclass(frozen=True)
class Whole(Spec):
    """A whole number between two limits, inclusive."""

    low : int
    high: int

    def check(self, value: Any, path: Path) -> list[Problem]:
        if isinstance(value, bool) or not isinstance(value, int):
            return [Problem(path, f"This should be {self.describe()}, not {kind_of(value)}.")]
        if not self.low <= value <= self.high:
            return [Problem(path, f"{value} is not {self.describe()}.")]
        return []

    def describe(self) -> str:
        return f"a whole number from {self.low} to {self.high}"


@dataclass(frozen=True)
class Number(Spec):
    """Any finite number, whole or decimal."""

    def check(self, value: Any, path: Path) -> list[Problem]:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value \
                or value in (float("inf"), float("-inf")):
            return [Problem(path, f"This should be a number, not {kind_of(value)}.")]
        return []

    def describe(self) -> str:
        return "a number"


@dataclass(frozen=True)
class Plain(Spec):
    """Any plain value: text, a number, true or false, or lists and mappings of them."""

    def check(self, value: Any, path: Path) -> list[Problem]:
        if value is None or isinstance(value, (str, int, float, bool)):
            return []
        if isinstance(value, list):
            return [problem for index, item in enumerate(value)
                    for problem in self.check(item, (*path, index))]
        if isinstance(value, dict):
            return [problem for name, item in value.items()
                    for problem in self.check(item, (*path, name))]
        return [Problem(path, "This is not a plain value.")]

    def describe(self) -> str:
        return "a plain value"


@dataclass(frozen=True)
class Choice(Spec):
    """One of a fixed set of words."""

    values: tuple[str, ...]

    def check(self, value: Any, path: Path) -> list[Problem]:
        if value in self.values:
            return []
        suggestion = hint(value, self.values)
        return [Problem(path, f"{shown(value)} is not one of {self.describe()}.{suggestion}")]

    def describe(self) -> str:
        return ", ".join(self.values)


@dataclass(frozen=True)
class ListOf(Spec):
    """A list whose items all follow one spec. A single item may be written without a list."""

    item       : Spec
    allow_single: bool = True

    def check(self, value: Any, path: Path) -> list[Problem]:
        if self.allow_single and not isinstance(value, list):
            return self.item.check(value, path)
        if not isinstance(value, list):
            return [Problem(path, f"This should be a list of {self.item.describe()}.")]
        if len(value) > MAX_LIST_LENGTH:
            return [Problem(path, f"This list is longer than {MAX_LIST_LENGTH} items.")]
        return [problem for index, item in enumerate(value)
                for problem in self.item.check(item, (*path, index))]

    def describe(self) -> str:
        return f"a list of {self.item.describe()}"


@dataclass(frozen=True)
class MapOf(Spec):
    """A mapping from names following ``key`` to values following ``value``."""

    key  : Text
    value: Spec

    def check(self, value: Any, path: Path) -> list[Problem]:
        if not isinstance(value, dict):
            return [Problem(path, f"This should be a mapping of names to {self.value.describe()}.")]
        problems = []
        for name, item in value.items():
            problems += [Problem((*path, name), problem.message)
                         for problem in self.key.check(name, (*path, name))]
            problems += self.value.check(item, (*path, name))
        return problems

    def describe(self) -> str:
        return f"a mapping of names to {self.value.describe()}"


@dataclass(frozen=True)
class Record(Spec):
    """A mapping with known fields. Unknown fields are refused, with a suggestion."""

    fields  : dict[str, Spec]
    required: frozenset[str] = frozenset()
    checks  : tuple[Callable[[dict[str, Any], Path], list[Problem]], ...] = field(default=())

    def check(self, value: Any, path: Path) -> list[Problem]:
        if not isinstance(value, dict):
            return [Problem(path, f"This should be a mapping with {self.describe()}.")]
        problems = [Problem(path, f"“{name}” is missing.")
                    for name in sorted(self.required - value.keys())]
        for name, item in value.items():
            spec = self.fields.get(name)
            if spec is None:
                suggestion = hint(name, self.fields)
                problems.append(Problem((*path, name),
                                        f"“{name}” is not a known setting here.{suggestion}"))
            else:
                problems += spec.check(item, (*path, name))
        if not problems:
            for extra in self.checks:
                problems += extra(value, path)
        return problems

    def describe(self) -> str:
        return "fields " + ", ".join(self.fields)


@dataclass(frozen=True)
class OneOf(Spec):
    """Any one of several specs, tried in order; the first one's problems are reported."""

    options    : tuple[Spec, ...]
    explanation: str

    def check(self, value: Any, path: Path) -> list[Problem]:
        first: list[Problem] | None = None
        for option in self.options:
            problems = option.check(value, path)
            if not problems:
                return []
            first = first if first is not None else problems
        return [Problem(path, f"This should be {self.explanation}.")] if first else []

    def describe(self) -> str:
        return self.explanation


# =============================================================================
# Helpers
# =============================================================================

def kind_of(value: Any) -> str:
    """Name the kind of a value in plain words."""
    if value is None:
        return "empty"
    if isinstance(value, bool):
        return "true or false"
    if isinstance(value, (int, float)):
        return "a number"
    if isinstance(value, str):
        return "text"
    if isinstance(value, list):
        return "a list"
    return "a mapping"


def shown(value: Any) -> str:
    """Quote a value for a message."""
    return f"“{value}”" if isinstance(value, str) else kind_of(value).capitalize()


def hint(value: Any, known: Any) -> str:
    """Suggest the closest known name, if one is close."""
    if not isinstance(value, str):
        return ""
    close = difflib.get_close_matches(value, list(known), n=1)
    return f" Did you mean “{close[0]}”?" if close else ""
