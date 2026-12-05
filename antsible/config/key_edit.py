"""Changing one top-level key (a list or a single value) in a config file's text, leaving every
other line as it was.

A form rewrites a whole file from what it shows; a change made to many files at once (a
credential given to every ticked template, say, or a new number of forks) touches only its own
key, so comments, order and layout elsewhere in each file are kept.
"""

# =============================================================================
# Imports
# =============================================================================

import json
import re

import yaml


# =============================================================================
# Constants
# =============================================================================

# A value written as it is; anything else is quoted.
PLAIN = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.@+/-]*$")


# =============================================================================
# Helpers
# =============================================================================

def _shown(value: str) -> str:
    """Text as YAML writes it plainly when that reads back as the same text (not as true, null,
    a number…), else in quotes."""
    return value if PLAIN.match(value) and yaml.safe_load(value) == value else json.dumps(value)


def _scalar(value: bool | int | str) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value) if isinstance(value, int) else _shown(value)


def _block(key: str, values: list[str]) -> list[str]:
    return [f"{key}:\n", *(f"  - {_shown(value)}\n" for value in values)]


def _span(node: yaml.Node, value: yaml.Node) -> tuple[int, int]:
    """The lines a key and its value take, the end not included."""
    end = value.end_mark
    return node.start_mark.line, end.line if end.column == 0 else end.line + 1


# =============================================================================
# Core logic
# =============================================================================

def _put(text: str, key: str, wanted: list[str], after: tuple[str, ...]) -> str:
    """``text`` with the lines ``key`` takes (none: the key is taken out) put where the key is, or
    where a new one goes."""
    root = yaml.compose(text, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
    if not isinstance(root, yaml.MappingNode):
        raise ValueError("The file is not a mapping.")
    lines  = text.splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    spans  = {name.value: _span(name, value) for name, value in root.value
              if isinstance(name, yaml.ScalarNode)}
    if key in spans:
        start, end = spans[key]
        # A block list ends where the next key starts: comments and blank lines before that
        # key belong to it, and stay.
        while end > start + 1 and (not lines[end - 1].strip()
                                   or lines[end - 1].lstrip().startswith("#")):
            end -= 1
        if root.flow_style or any(other != key and (s < end and start < e)
                                  for other, (s, e) in spans.items()):
            raise ValueError(f"“{key}” shares its lines with other keys.")
        return "".join(lines[:start] + wanted + lines[end:])
    if not wanted:
        return text
    if root.flow_style:
        raise ValueError("The file is written on one line.")
    place = next((spans[name][1] for name in after if name in spans), len(lines))
    return "".join(lines[:place] + wanted + lines[place:])


def with_list(text: str, key: str, values: list[str], after: tuple[str, ...] = ()) -> str:
    """``text`` with its top-level ``key`` set to ``values`` (left out when empty). A key that is
    not there yet goes after the first of ``after`` the file has, else at the end. Raises
    ``ValueError`` for a file that is not a mapping, or whose key is not on lines of its own."""
    return _put(text, key, _block(key, values) if values else [], after)


def with_scalar(text: str, key: str, value: bool | int | str | None,
                after: tuple[str, ...] = ()) -> str:
    """``text`` with its top-level ``key`` set to one value (a flag as true or false, text quoted
    when it needs it), or left out for ``None``. Placed and refused as ``with_list`` does."""
    return _put(text, key, [] if value is None else [f"{key}: {_scalar(value)}\n"], after)
