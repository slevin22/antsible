"""A config change in plain words, shown before its line-by-line difference: "Adds the credential
deploy-ssh", "Changes limit from web1 to web1, web2", "Removes vars.http_port". Read from both
versions' YAML; text that cannot be read gets no summary (the difference still shows)."""

# =============================================================================
# Imports
# =============================================================================

from typing import Any

from antsible.config.yaml_lines import YamlProblem, read_yaml
from antsible.redaction         import Redactor


# =============================================================================
# Constants
# =============================================================================

MAX_LINES = 12
MAX_SHOWN = 40


# =============================================================================
# Helpers
# =============================================================================

def _shown(value: Any) -> str:
    """A value in a few words."""
    if isinstance(value, dict):
        return f"({len(value)} setting{'s' if len(value) != 1 else ''})"
    if isinstance(value, list):
        if all(not isinstance(item, (dict, list)) for item in value):
            text = ", ".join(map(str, value)) or "nothing"
        else:
            text = f"({len(value)} items)"
    elif isinstance(value, bool):
        text = "on" if value else "off"
    else:
        text = "nothing" if value in (None, "") else str(value)
    return text if len(text) <= MAX_SHOWN else text[:MAX_SHOWN - 1] + "…"


# Says whether a name looks secret (db_password, api_token); such values are never shown. The
# config's own ``credentials`` lists and maps only name credentials, so they are shown.
_NAMES = Redactor(safe_keys=("credentials",))


def _secret(path: tuple[str, ...]) -> bool:
    return any(_NAMES.is_sensitive_key(part) for part in path)


def _label(path: tuple[str, ...]) -> str:
    return ".".join(path)


def _plain(items: list[Any]) -> bool:
    return all(not isinstance(item, (dict, list)) for item in items)


def _compare(old: Any, new: Any, path: tuple[str, ...], lines: list[str]) -> None:
    if isinstance(old, dict) and isinstance(new, dict):
        for key in new:
            if key not in old:
                where = (*path, str(key))
                lines.append(f"Adds {_label(where)}" if _secret(where)
                             else f"Adds {_label(where)}: {_shown(new[key])}")
        for key in old:
            if key not in new:
                lines.append(f"Removes {_label((*path, str(key)))}")
            elif old[key] != new[key]:
                _compare(old[key], new[key], (*path, str(key)), lines)
        return
    if _secret(path):
        # The line-by-line change below still shows the file; this summary never repeats it.
        lines.append(f"Changes {_label(path)}")
        return
    if isinstance(old, list) and isinstance(new, list) and _plain(old) and _plain(new):
        added   = [item for item in new if item not in old]
        removed = [item for item in old if item not in new]
        if added:
            lines.append(f"Adds {', '.join(map(str, added))} to {_label(path)}")
        if removed:
            lines.append(f"Removes {', '.join(map(str, removed))} from {_label(path)}")
        if not added and not removed:
            lines.append(f"Reorders {_label(path)}")
        return
    lines.append(f"Changes {_label(path) or 'the file'} from {_shown(old)} to {_shown(new)}")


def _value(text: str | None) -> Any:
    if text is None:
        return None
    try:
        return read_yaml(text).value
    except (YamlProblem, ValueError):
        raise ValueError from None


# =============================================================================
# Core logic
# =============================================================================

def describe(before: str | None, after: str | None) -> list[str]:
    """A file's change in plain words, longest lists cut short."""
    if before is None and after is None:
        return []
    if after is None:
        return ["Removes this file"]
    try:
        old, new = _value(before), _value(after)
    except ValueError:
        return []
    if before is None:
        named = new.get("name") if isinstance(new, dict) else None
        return [f"Makes this file{f', for {named}' if named else ''}"]
    if old == new:
        return ["Changes only layout or comments"] if before != after else []
    lines: list[str] = []
    _compare(old, new, (), lines)
    if len(lines) > MAX_LINES:
        lines = [*lines[:MAX_LINES], f"and {len(lines) - MAX_LINES} more changes"]
    return lines


__all__ = ["describe"]
