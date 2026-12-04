"""An inventory's rules source: groups and variables worked out from each host as the inventory
is read, kept as a plain config file for Ansible's ``constructed`` inventory plugin.

The file is Ansible's own (``ansible-inventory -i rules.yml`` reads it without Antsible), and
what it may say is held to what the Groups editor means: group conditions and variables written
as Jinja expressions of the hosts' variables, never anything that reaches outside them. Each
expression is parsed with Jinja's own parser and every part of it must be on the allowlist
below; anything else (attributes, calls, lookups, templates inside templates) is refused. Python
from a person is never run: on the server that would be the same as giving them a shell.

Checked where the config is checked (the loader) and again whenever the file is given to Ansible
(inventories.InventoryPaths), so a file changed behind Antsible's back is refused too.
"""

# =============================================================================
# Imports
# =============================================================================

from typing import Any

import yaml

from jinja2         import TemplateError, nodes
from jinja2.sandbox import ImmutableSandboxedEnvironment


# =============================================================================
# Constants
# =============================================================================

PLUGINS          = ("constructed", "ansible.builtin.constructed")
MAX_EXPRESSION   = 2_000
MAX_ENTRIES      = 200
MAX_FILE_BYTES   = 256 * 1024
# What a rules file may hold, beside plugin: (and use_vars_plugins: false).
TOP_KEYS         = frozenset({"plugin", "strict", "groups", "compose", "keyed_groups",
                              "leading_separator", "use_vars_plugins"})
KEYED_KEYS       = frozenset({"key", "prefix", "separator", "default_value", "parent_group"})
FILTERS          = frozenset({"default", "d", "lower", "upper", "trim", "int", "float", "string",
                              "length", "regex_replace", "regex_search", "replace", "split",
                              "join", "first", "last", "bool"})
TESTS            = frozenset({"defined", "undefined", "match", "search", "regex", "equalto",
                              "none", "string", "number", "version"})
# Names that would fetch from outside the inventory if they could be called; never needed.
REFUSED_NAMES    = frozenset({"lookup", "query", "q"})
# Jinja's own markers: an expression never holds a template, a statement or a comment.
REFUSED_TEXT     = ("{{", "}}", "{%", "%}", "{#", "#}", "__")
COMPARISONS      = frozenset({"eq", "ne", "lt", "lteq", "gt", "gteq", "in", "notin"})
LITERALS         = (str, int, float, bool, type(None))

_ENVIRONMENT = ImmutableSandboxedEnvironment()


# =============================================================================
# Helpers
# =============================================================================

def _node_problem(node: nodes.Node) -> str:
    """Why one parsed piece of an expression is refused, or "" when it and everything in it is
    on the allowlist."""
    if isinstance(node, nodes.Name):
        if node.ctx != "load" or node.name.startswith("_") or node.name in REFUSED_NAMES:
            return f"“{node.name}” cannot be used here."
        return ""
    if isinstance(node, nodes.Const):
        return "" if isinstance(node.value, LITERALS) else "Only text, numbers, true, false " \
                                                           "and none are allowed as values."
    if isinstance(node, nodes.List | nodes.Tuple):
        if all(isinstance(item, nodes.Const) and isinstance(item.value, LITERALS)
               for item in node.items):
            return ""
        return "A list may hold only text, numbers, true, false and none."
    if isinstance(node, nodes.Compare):
        wrong = [operand.op for operand in node.ops if operand.op not in COMPARISONS]
        if wrong:
            return f"The comparison “{wrong[0]}” is not allowed."
        return _all_problem([node.expr, *(operand.expr for operand in node.ops)])
    if isinstance(node, nodes.And | nodes.Or):
        return _all_problem([node.left, node.right])
    if isinstance(node, nodes.Not | nodes.Neg | nodes.Pos):
        return _node_problem(node.node)
    if isinstance(node, nodes.CondExpr):
        return _all_problem([node.test, node.expr1,
                             *([node.expr2] if node.expr2 is not None else [])])
    if isinstance(node, nodes.Filter | nodes.Test):
        kind, allowed = ("filter", FILTERS) if isinstance(node, nodes.Filter) else ("test", TESTS)
        if node.name not in allowed:
            return f"The {kind} “{node.name}” is not allowed; use one of " \
                   f"{', '.join(sorted(allowed))}."
        if node.dyn_args is not None or node.dyn_kwargs is not None:
            return f"The {kind} “{node.name}” takes its arguments one by one, not unpacked."
        return _all_problem([*([node.node] if node.node is not None else []), *node.args,
                             *(keyword.value for keyword in node.kwargs)])
    if isinstance(node, nodes.Getitem):
        literal = isinstance(node.arg, nodes.Const) and isinstance(node.arg.value, str | int) \
            and not isinstance(node.arg.value, bool)
        if not literal:
            return "Square brackets may hold only a name in quotes or a number, as in " \
                   "hostvars['web1']."
        return _node_problem(node.node)
    if isinstance(node, nodes.Getattr):
        return f"“.{node.attr}” is not allowed: name a variable, or use ['{node.attr}']."
    if isinstance(node, nodes.BinExpr | nodes.Concat):
        return "Arithmetic and joining with ~ are not allowed; use a filter such as | join."
    if isinstance(node, nodes.Call):
        return "Calling something is not allowed; use a filter (| lower) or a test (is match)."
    return f"{type(node).__name__} is not allowed here."


def _all_problem(found: list[nodes.Node]) -> str:
    return next((problem for problem in map(_node_problem, found) if problem), "")


# =============================================================================
# Core Logic
# =============================================================================

def expression_problem(expression: Any) -> str:
    """Why a group condition or a variable's expression is refused, or "" when it is a Jinja
    expression made only of what the allowlist names."""
    if not isinstance(expression, str) or not expression.strip():
        return "Give a Jinja expression, such as inventory_hostname is match('web')."
    if len(expression) > MAX_EXPRESSION:
        return f"An expression may be at most {MAX_EXPRESSION} characters."
    if "__" in expression:
        return "“__” is not allowed in an expression."
    marker = next((text for text in REFUSED_TEXT if text in expression), None)
    if marker is not None:
        return f"“{marker}” is not allowed: write the expression alone, without {{{{ }}}}."
    try:
        parsed = _ENVIRONMENT.parse("{{ " + expression + " }}")
    except TemplateError as error:
        return f"This is not a Jinja expression: {error.message or error}."
    outputs = parsed.body
    if len(outputs) != 1 or not isinstance(outputs[0], nodes.Output) \
            or len(outputs[0].nodes) != 1:
        return "Give one expression."
    return _node_problem(outputs[0].nodes[0])


def _entries_problems(value: Any, key: str) -> list[str]:
    """Problems of ``groups:`` or ``compose:``: each a name (a group's, a variable's) and an
    expression."""
    if not isinstance(value, dict):
        return [f"{key}: give a mapping of a name to an expression."]
    if len(value) > MAX_ENTRIES:
        return [f"{key}: at most {MAX_ENTRIES} entries."]
    problems = []
    for name, expression in value.items():
        if not isinstance(name, str) or not name.isidentifier() or name.startswith("_"):
            problems.append(f"{key}: “{name}” is not a name of letters, digits and _, "
                            "not starting with _ or a digit.")
            continue
        found = expression_problem(expression)
        if found:
            problems.append(f"{key}.{name}: {found}")
    return problems


def _keyed_problems(value: Any) -> list[str]:
    if not isinstance(value, list):
        return ["keyed_groups: give a list."]
    if len(value) > MAX_ENTRIES:
        return [f"keyed_groups: at most {MAX_ENTRIES} entries."]
    problems = []
    for index, entry in enumerate(value, 1):
        place = f"keyed_groups, entry {index}"
        if not isinstance(entry, dict) or "key" not in entry:
            problems.append(f"{place}: give a key, an expression such as tier.")
            continue
        unknown = sorted(str(name) for name in entry if name not in KEYED_KEYS)
        if unknown:
            problems.append(f"{place}: “{unknown[0]}” is not allowed here.")
        found = expression_problem(entry["key"])
        if found:
            problems.append(f"{place}: {found}")
        for name in KEYED_KEYS - {"key"}:
            text = entry.get(name)
            if text is not None and (not isinstance(text, str) or any(
                    marker in text for marker in REFUSED_TEXT)):
                problems.append(f"{place}: {name} is plain text, without {{{{ }}}}.")
    return problems


def rules_problems(text: str) -> list[str]:
    """Why a rules file cannot be used, each in words; none when it is a constructed plugin
    config whose every expression is on the allowlist."""
    if len(text.encode("utf-8", "replace")) > MAX_FILE_BYTES:
        return [f"A rules file may be at most {MAX_FILE_BYTES // 1024} KB."]
    try:
        # Composed as plain data: no tags run, and aliases are refused below.
        events = list(yaml.parse(text, Loader=yaml.SafeLoader))
        if any(isinstance(event, yaml.AliasEvent) for event in events):
            return ["Anchors and aliases (& and *) are not allowed in a rules file."]
        value = yaml.safe_load(text)
    except yaml.YAMLError as error:
        return [f"This is not valid YAML: {getattr(error, 'problem', error)}."]
    if not isinstance(value, dict):
        return ["Give plugin: ansible.builtin.constructed, then groups: and compose:."]
    problems = []
    unknown = sorted(str(key) for key in value if key not in TOP_KEYS)
    if unknown:
        problems.append(f"“{unknown[0]}” is not allowed in a rules file; it takes "
                        f"{', '.join(sorted(TOP_KEYS))}.")
    if value.get("plugin") not in PLUGINS:
        problems.append("plugin: must be ansible.builtin.constructed.")
    if "strict" in value and not isinstance(value["strict"], bool):
        problems.append("strict: is true or false.")
    if value.get("use_vars_plugins", False) is not False:
        problems.append("use_vars_plugins: may only be false.")
    if "leading_separator" in value and not isinstance(value["leading_separator"], bool):
        problems.append("leading_separator: is true or false.")
    if value.get("groups") is not None:
        problems += _entries_problems(value["groups"], "groups")
    if value.get("compose") is not None:
        problems += _entries_problems(value["compose"], "compose")
    if value.get("keyed_groups") is not None:
        problems += _keyed_problems(value["keyed_groups"])
    return problems
