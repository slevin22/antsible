"""Read one YAML config file into plain values, remembering the line each value came from.

Config files are written by people and read by a server that holds secrets, so the reader
accepts only what config needs: mappings, lists and plain scalars. Anchors, aliases, merge
keys, tags and repeated keys are refused, since each either hides where a value came from or
can be used to make a small file expand without limit.
"""

# =============================================================================
# Imports
# =============================================================================

import re

from dataclasses import dataclass
from typing      import Any, ClassVar

import yaml


# =============================================================================
# Constants
# =============================================================================

MAX_FILE_BYTES = 256 * 1024
MAX_DEPTH      = 32

# The tags a plain YAML scalar, list or mapping resolves to. Anything else was asked for.
PLAIN_TAGS = frozenset({
    "tag:yaml.org,2002:str",
    "tag:yaml.org,2002:int",
    "tag:yaml.org,2002:float",
    "tag:yaml.org,2002:bool",
    "tag:yaml.org,2002:null",
    "tag:yaml.org,2002:seq",
    "tag:yaml.org,2002:map",
})

MERGE_TAG = "tag:yaml.org,2002:merge"
BOOL_TAG  = "tag:yaml.org,2002:bool"

# YAML 1.2 booleans. YAML 1.1, which PyYAML follows, also reads on, off, yes, no, y and n as
# true and false, so ``on: all`` or a country code ``no`` would silently change meaning.
BOOL_PATTERN = re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$")


# =============================================================================
# Types
# =============================================================================

Path = tuple[str | int, ...]


class YamlProblem(Exception):
    """A file could not be read as config. ``line`` counts from 1."""

    def __init__(self, message: str, line: int) -> None:
        super().__init__(message)
        self.message = message
        self.line    = line


@dataclass(frozen=True)
class Located:
    """A file's values and, for each place in them, the line it starts on."""

    value: Any
    lines: dict[Path, int]

    def line_of(self, path: Path) -> int:
        """Return the line of a place, or of the nearest place that contains it."""
        while path not in self.lines and path:
            path = path[:-1]
        return self.lines.get(path, 1)


# =============================================================================
# Helpers
# =============================================================================

class _Loader(yaml.SafeLoader):
    """A safe loader with YAML 1.2 booleans that refuses anchors and aliases while composing."""

    yaml_implicit_resolvers: ClassVar[dict[Any, Any]] = {
        first: [(tag, pattern) for tag, pattern in resolvers if tag != BOOL_TAG]
        for first, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
    }

    def compose_node(self, parent: Any, index: Any) -> Any:
        if self.check_event(yaml.AliasEvent):
            line = _line(self.peek_event())
            raise YamlProblem("Aliases (*name) are not allowed in config.", line)
        event = self.peek_event()
        if getattr(event, "anchor", None):
            raise YamlProblem("Anchors (&name) are not allowed in config.", _line(event))
        return super().compose_node(parent, index)


def _line(mark_holder: Any) -> int:
    return mark_holder.start_mark.line + 1


def _check_tag(node: yaml.Node) -> None:
    if node.tag not in PLAIN_TAGS:
        raise YamlProblem(f"Tags such as {node.tag} are not allowed in config.", _line(node))


def _convert(loader: _Loader, node: yaml.Node, path: Path, lines: dict[Path, int]) -> Any:
    """Turn a node into a plain value, recording lines and refusing what config never needs."""
    if len(path) > MAX_DEPTH:
        raise YamlProblem("This is nested too deeply.", _line(node))
    lines[path] = _line(node)
    _check_tag(node)

    if isinstance(node, yaml.MappingNode):
        return _convert_mapping(loader, node, path, lines)
    if isinstance(node, yaml.SequenceNode):
        return [_convert(loader, item, (*path, index), lines)
                for index, item in enumerate(node.value)]
    return loader.construct_object(node, deep=True)


def _convert_mapping(loader: _Loader, node: yaml.MappingNode, path: Path,
                     lines: dict[Path, int]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key_node, value_node in node.value:
        if key_node.tag == MERGE_TAG:
            raise YamlProblem("Merge keys (<<) are not allowed in config.", _line(key_node))
        _check_tag(key_node)
        key = loader.construct_object(key_node)
        if not isinstance(key, str):
            raise YamlProblem(f"The key {key!r} must be text.", _line(key_node))
        if key in result:
            raise YamlProblem(f"“{key}” is given twice.", _line(key_node))
        result[key] = _convert(loader, value_node, (*path, key), lines)
    return result


_Loader.add_implicit_resolver(BOOL_TAG, BOOL_PATTERN, list("tTfF"))


def _construct_bool(loader: _Loader, node: yaml.ScalarNode) -> bool:
    return str(loader.construct_scalar(node)).lower() == "true"


_Loader.add_constructor(BOOL_TAG, _construct_bool)


# =============================================================================
# Core Logic
# =============================================================================

def read_yaml(text: str) -> Located:
    """Return a config file's values and their lines, or raise ``YamlProblem``."""
    if len(text.encode("utf-8")) > MAX_FILE_BYTES:
        raise YamlProblem(f"This file is larger than {MAX_FILE_BYTES // 1024} KiB.", 1)

    loader = _Loader(text)
    try:
        node = loader.get_single_node()
        if node is None:
            return Located({}, {(): 1})
        lines: dict[Path, int] = {}
        value = _convert(loader, node, (), lines)
    except yaml.MarkedYAMLError as error:
        mark = error.problem_mark or error.context_mark
        line = mark.line + 1 if mark is not None else 1
        raise YamlProblem(f"This is not valid YAML: {error.problem}.", line) from error
    except yaml.YAMLError as error:
        raise YamlProblem(f"This is not valid YAML: {error}.", 1) from error
    finally:
        loader.dispose()
    return Located(value, lines)
