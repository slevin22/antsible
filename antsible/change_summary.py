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
            text = f"({len(value)} item{'s' if len(value) != 1 else ''})"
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


def _item(entry: dict[Any, Any]) -> str:
    """One mapping in a list in a few words: a grant as "local:tester can view on all", any other
    as "key=value, …" (a secret-looking name only named, its value never shown)."""
    if entry.keys() == {"to", "can", "on"}:
        on = entry["on"]
        where = ", ".join(map(str, on)) if isinstance(on, list) else on
        return f"{entry['to']} can {entry['can']} on {where}"
    return ", ".join(f"{key} (hidden)" if _NAMES.is_sensitive_key(str(key))
                     else f"{key}={_shown(value)}" for key, value in entry.items()) or "nothing"


def _maps(path: tuple[str, ...], old: list[Any], new: list[Any], lines: list[str]) -> None:
    """What a list of mappings (grants, …) gained, lost or changed. A removed and an added item
    that start with the same value (a grant's ``to``) are one that changed."""
    noun    = "a grant" if path == ("grants",) else "an item"
    added   = [item for item in new if item not in old]
    removed = [item for item in old if item not in new]
    changed = []
    for gone in list(removed):
        key  = next(iter(gone.values()), None)
        same = next((item for item in added if next(iter(item.values()), None) == key), None)
        if same is not None:
            removed.remove(gone)
            added.remove(same)
            changed.append((gone, same))
    lines += [f"Adds {noun}: {_item(item)}" for item in added]
    lines += [f"Removes {noun}: {_item(item)}" for item in removed]
    lines += [f"Changes {noun}: from {_item(gone)} to {_item(item)}" for gone, item in changed]
    if not (added or removed or changed):
        lines.append(f"Reorders {_label(path)}")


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
    if (isinstance(old, list) and isinstance(new, list) and (old or new)
            and all(isinstance(item, dict) for item in (*old, *new))):
        _maps(path, old, new, lines)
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
