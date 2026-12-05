"""Changing one top-level list in a config file's text, leaving every other line as it was.

A form rewrites a whole file from what it shows; a change made to many files at once (a
credential given to every ticked template, say) touches only its own key, so comments, order
and layout elsewhere in each file are kept.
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
PLAIN = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.@+-]*$")


# =============================================================================
# Helpers
# =============================================================================

def _shown(value: str) -> str:
    return value if PLAIN.match(value) and value.lower() not in ("true", "false", "null", "yes",
                                                                 "no", "on", "off", "~") \
        else json.dumps(value)


def _block(key: str, values: list[str]) -> list[str]:
    return [f"{key}:\n", *(f"  - {_shown(value)}\n" for value in values)]


def _span(node: yaml.Node, value: yaml.Node) -> tuple[int, int]:
    """The lines a key and its value take, the end not included."""
    end = value.end_mark
    return node.start_mark.line, end.line if end.column == 0 else end.line + 1


# =============================================================================
# Core logic
# =============================================================================

def with_list(text: str, key: str, values: list[str], after: tuple[str, ...] = ()) -> str:
    """``text`` with its top-level ``key`` set to ``values`` (left out when empty). A key that is
    not there yet goes after the first of ``after`` the file has, else at the end. Raises
    ``ValueError`` for a file that is not a mapping, or whose key is not on lines of its own."""
    root = yaml.compose(text, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
    if not isinstance(root, yaml.MappingNode):
        raise ValueError("The file is not a mapping.")
    lines  = text.splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    spans  = {name.value: _span(name, value) for name, value in root.value
              if isinstance(name, yaml.ScalarNode)}
    wanted = _block(key, values) if values else []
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
    if not values:
        return text
    if root.flow_style:
        raise ValueError("The file is written on one line.")
    place = next((spans[name][1] for name in after if name in spans), len(lines))
    return "".join(lines[:place] + wanted + lines[place:])
