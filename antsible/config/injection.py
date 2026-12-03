"""Templates in credential types: how a custom credential type turns its fields into the environment
variables, extra variables and files a run is given.

Templates are Jinja, run in the immutable sandbox with undefined names refused, and see only
``fields`` (the credential's values) and ``files`` (the paths of the files the type writes). So
``{{ fields.token }}`` or ``--config {{ files.config }}``.
"""

# =============================================================================
# Imports
# =============================================================================

from typing import Any

from jinja2         import StrictUndefined, TemplateError, nodes
from jinja2.sandbox import ImmutableSandboxedEnvironment


# =============================================================================
# Constants
# =============================================================================

NAMES = ("fields", "files")

_ENVIRONMENT = ImmutableSandboxedEnvironment(autoescape=False, undefined=StrictUndefined,
                                             keep_trailing_newline=True)


# =============================================================================
# Types
# =============================================================================

class InjectionFailed(Exception):
    """A credential type's template could not be filled. The message names no secret."""


# =============================================================================
# Core Logic
# =============================================================================

def template_problem(text: str, known: dict[str, set[str]]) -> str | None:
    """Why a template cannot be used, or ``None``: it must parse, and name only ``fields.x``
    and ``files.y`` that the type has."""
    try:
        parsed = _ENVIRONMENT.parse(text)
    except TemplateError as error:
        return f"it cannot be read: {error.message or error}."
    for name in parsed.find_all(nodes.Name):
        if name.name not in NAMES:
            return f"“{name.name}” is not known here; use fields.<name> or files.<name>."
    for found in parsed.find_all(nodes.Getattr):
        if isinstance(found.node, nodes.Name) and found.node.name in known \
                and found.attr not in known[found.node.name]:
            return f"this type has no {found.node.name[:-1]} “{found.attr}”."
    return None


def fields_used(text: str) -> set[str]:
    """The fields a template reads (``fields.x`` or ``fields["x"]``)."""
    try:
        parsed = _ENVIRONMENT.parse(text)
    except TemplateError:
        return set()
    used = {found.attr for found in parsed.find_all(nodes.Getattr)
            if isinstance(found.node, nodes.Name) and found.node.name == "fields"}
    used |= {str(found.arg.value) for found in parsed.find_all(nodes.Getitem)
             if isinstance(found.node, nodes.Name) and found.node.name == "fields"
             and isinstance(found.arg, nodes.Const)}
    return used


def reads_all_fields(text: str) -> bool:
    """Whether a template reads ``fields`` other than one named field at a time (as with
    ``fields|tojson``), so which fields it shows cannot be told."""
    try:
        parsed = _ENVIRONMENT.parse(text)
    except TemplateError:
        return True
    named = sum(1 for found in parsed.find_all(nodes.Getattr)
                if isinstance(found.node, nodes.Name) and found.node.name == "fields")
    named += sum(1 for found in parsed.find_all(nodes.Getitem)
                 if isinstance(found.node, nodes.Name) and found.node.name == "fields"
                 and isinstance(found.arg, nodes.Const))
    every = sum(1 for found in parsed.find_all(nodes.Name) if found.name == "fields")
    return every > named


def render(text: str, fields: dict[str, str], files: dict[str, str]) -> str:
    """Fill a template with a credential's values and its files' paths."""
    try:
        return _ENVIRONMENT.from_string(text).render(fields=fields, files=files)
    except TemplateError as error:
        # The message may quote the template, never a value: values only appear when output.
        raise InjectionFailed(f"A credential type's template could not be filled: {error}."
                              ) from error


def values_view(values: dict[str, Any]) -> dict[str, str]:
    """Field values as text for templates."""
    return {name: value.decode("utf-8", "replace") if isinstance(value, (bytes, bytearray))
            else str(value) for name, value in values.items()}
