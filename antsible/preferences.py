"""Each person's preferences, such as panel sizes and order, kept as a small YAML file.

Preferences follow the project's rule that everything is editable both ways: the GUI writes
``antsible.d/preferences/<method>/<name>.yml`` and a person may edit it by hand. Panel
layouts and organization accents are kept; anything else in the file is left as it is.
"""

# =============================================================================
# Imports
# =============================================================================

import os
import re
import tempfile

from collections.abc import Callable
from http            import HTTPStatus
from pathlib         import Path
from typing          import Any

import yaml

from antsible.auth.identity     import Identity
from antsible.routes.auth       import Reply, problem
from antsible.config.schema     import Plain
from antsible.config.yaml_lines import YamlProblem, read_yaml


# =============================================================================
# Constants
# =============================================================================

FOLDER       = "preferences"
MAX_BYTES    = 64 * 1024
LOCAL_PERSON = ("local", "local")
SAFE_NAME    = re.compile(r"[^A-Za-z0-9_.@-]")
PAGE_NAME    = re.compile(r"^[a-z][a-z0-9-]{0,40}$")
ORG_NAME     = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")
ACCENT       = re.compile(r"^#[0-9a-fA-F]{6}$")
VARIABLE     = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,59}$")
MAX_ACCENTS  = 12
MAX_COLUMNS  = 8


# =============================================================================
# Helpers
# =============================================================================

def _file_name(identity: Identity | None) -> tuple[str, str]:
    method, name = (identity.method, identity.username) if identity is not None else LOCAL_PERSON
    safe = SAFE_NAME.sub(lambda found: f"%{ord(found.group(0)):02x}", name)
    return SAFE_NAME.sub("_", method), (safe or "_")[:120]


def _panels_problem(panels: Any) -> str | None:
    """Why a set of panel layouts cannot be kept, or ``None`` when it can."""
    if not isinstance(panels, dict) or not all(isinstance(page, str) and PAGE_NAME.match(page)
                                               for page in panels):
        return "Panel layouts are kept by page name."
    if Plain().check(panels, ()):
        return "Panel layouts hold plain values only."
    if len(yaml.safe_dump(panels)) > MAX_BYTES // 2:
        return "These panel layouts are too large to keep."
    return None


def _flag(value: Any) -> str | None:
    return None if isinstance(value, bool) else "This is yes or no."


def _colors(value: Any) -> str | None:
    if not (isinstance(value, list) and len(value) <= MAX_ACCENTS
            and all(isinstance(item, str) and ACCENT.match(item) for item in value)):
        return f"Up to {MAX_ACCENTS} colors such as #2f8f7a."
    return None


def _columns(value: Any) -> str | None:
    if not (isinstance(value, list) and len(value) <= MAX_COLUMNS
            and all(isinstance(item, str) and VARIABLE.match(item) for item in value)):
        return f"Up to {MAX_COLUMNS} variable names."
    return None


# The Runs page's extra columns.
RUN_COLUMNS = ("launched_by", "template", "inventory", "hosts")


def _run_columns(value: Any) -> str | None:
    if not (isinstance(value, list) and all(item in RUN_COLUMNS for item in value)):
        return f"Some of: {', '.join(RUN_COLUMNS)}."
    return None


# Each table's chosen columns, by the table's name.
TABLE_NAME = re.compile(r"^[a-z][a-z0-9-]{0,40}$")
COLUMN_KEY = re.compile(r"^[A-Za-z0-9_.:-]{1,100}$")


def _table(name: Any, keys: Any) -> bool:
    return (isinstance(name, str) and TABLE_NAME.match(name) is not None
            and isinstance(keys, list) and len(keys) <= 60
            and all(isinstance(key, str) and COLUMN_KEY.match(key) for key in keys))


def _tables(value: Any) -> str | None:
    if not (isinstance(value, dict) and len(value) <= 50
            and all(_table(name, keys) for name, keys in value.items())):
        return "Tables by name, each with up to 60 column names."
    return None


SUBSCRIBED  = re.compile(r"^(?:template|workflow):[a-z0-9][a-z0-9_-]{0,62}"
                         r"/[a-z0-9][a-z0-9_-]{0,62}$")
MAX_SUBSCRIPTIONS = 100


def _subscriptions(value: Any) -> str | None:
    if not (isinstance(value, list) and len(value) <= MAX_SUBSCRIPTIONS and all(
            isinstance(item, dict) and set(item) <= {"thing", "when"}
            and isinstance(item.get("thing"), str) and SUBSCRIBED.match(item["thing"])
            and item.get("when", "failure") in ("failure", "fixed", "always") for item in value)):
        return (f"Up to {MAX_SUBSCRIPTIONS} subscriptions, each a template or workflow and "
                f"when: failure, fixed or always.")
    return None


# The options a person may set, each with what makes a value acceptable. Anything else in a
# preferences file is left as it is and never sent to pages.
def _nav(value: Any) -> str | None:
    return None if value in ("side", "top") else "The bar is side or top; leave it out for slim."


OPTIONS: dict[str, Callable[[Any], str | None]] = {
    "nav"          : _nav,       # The page bar as a side bar or across the top (slim if unset).
    "vim_keys"     : _flag,      # The code editor starts with Vim keys.
    "show_diff"    : _flag,      # Reviews open with the file change shown, not only the summary.
    "own_accents"  : _colors,    # Colors a person added to their accent row.
    "host_columns" : _columns,   # Variables the host tables show as columns.
    "run_columns"  : _run_columns,  # The Runs page's extra columns.
    "tables"       : _tables,    # Each table's chosen columns.
    "subscriptions": _subscriptions,  # Templates and workflows the person hears about.
}


# =============================================================================
# Core Logic
# =============================================================================

class Preferences:
    """Reads and writes each person's preferences file."""

    def __init__(self, config_root: Path) -> None:
        self.root = config_root / FOLDER

    def _path(self, identity: Identity | None) -> Path:
        method, name = _file_name(identity)
        return self.root / method / f"{name}.yml"

    def read(self, identity: Identity | None) -> dict[str, Any]:
        """A person's preferences; empty when there is no file or it cannot be read."""
        try:
            text = self._path(identity).read_text(encoding="utf-8")
            found = read_yaml(text).value if text.strip() else {}
        except (OSError, UnicodeDecodeError, YamlProblem):
            return {}
        return found if isinstance(found, dict) else {}

    def write(self, identity: Identity | None, preferences: dict[str, Any]) -> None:
        """Replace a person's preferences file all at once."""
        path = self._path(identity)
        path.parent.mkdir(parents=True, exist_ok=True)
        text = ("# Your Antsible preferences. Antsible writes this file; you may edit it too.\n"
                + yaml.safe_dump(preferences, sort_keys=False, allow_unicode=True))
        handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".antsible-", suffix=".tmp")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as sink:
                sink.write(text)
            os.chmod(temporary, 0o600)
            os.replace(temporary, path)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise

    # -- routes ---------------------------------------------------------------

    def of(self, person: Identity | None) -> Reply:
        """The preferences the GUI uses."""
        found = self.read(person)
        accents = found.get("accents", {})
        options = found.get("options", {})
        return Reply({"panels": found.get("panels", {}),
                      "accents": accents if isinstance(accents, dict) else {},
                      "options": {name: value for name, value in
                                  (options.items() if isinstance(options, dict) else [])
                                  if name in OPTIONS and OPTIONS[name](value) is None}})

    def set_options(self, person: Identity | None, _age: float | None,
                    body: dict[str, Any]) -> Reply:
        """Change some of a person's options; ``None`` puts one back to its default."""
        changes = body.get("options")
        if not isinstance(changes, dict) or not changes:
            return problem("Say which options change.", HTTPStatus.UNPROCESSABLE_ENTITY)
        for name, value in changes.items():
            if name not in OPTIONS:
                return problem(f"There is no option called {str(name)[:40]}.",
                               HTTPStatus.UNPROCESSABLE_ENTITY)
            wrong = None if value is None else OPTIONS[name](value)
            if wrong:
                return problem(wrong, HTTPStatus.UNPROCESSABLE_ENTITY)
        current = self.read(person)
        kept    = current.get("options")
        options: dict[str, Any] = kept if isinstance(kept, dict) else {}
        for name, value in changes.items():
            if value is None:
                options.pop(name, None)
            else:
                options[name] = value
        if options:
            current["options"] = options
        else:
            current.pop("options", None)
        self.write(person, current)
        return self.of(person)

    def set_accent(self, person: Identity | None, _age: float | None,
                   body: dict[str, Any]) -> Reply:
        """Keep the accent a person chose for an organization: a color, ``scheme`` for the
        color scheme's own, or nothing to follow the organization's."""
        organization, accent = body.get("org"), body.get("accent")
        if not isinstance(organization, str) or not ORG_NAME.match(organization):
            return problem("Name the organization.", HTTPStatus.UNPROCESSABLE_ENTITY)
        if accent not in (None, "", "scheme") and not (isinstance(accent, str)
                                                       and ACCENT.match(accent)):
            return problem("An accent is a color such as #2f8f7a.", HTTPStatus.UNPROCESSABLE_ENTITY)
        current = self.read(person)
        kept    = current.get("accents")
        accents: dict[str, str] = kept if isinstance(kept, dict) else {}
        if accent:
            accents[organization] = accent.lower()
        else:
            accents.pop(organization, None)
        if accents:
            current["accents"] = accents
        else:
            current.pop("accents", None)
        self.write(person, current)
        return Reply({"accents": accents})

    def set_panels(self, person: Identity | None, _age: float | None,
                   body: dict[str, Any]) -> Reply:
        """Keep a person's panel layouts. An empty mapping forgets them all."""
        panels = body.get("panels")
        wrong  = _panels_problem(panels)
        if wrong:
            return problem(wrong, HTTPStatus.UNPROCESSABLE_ENTITY)
        current = self.read(person)
        if panels:
            current["panels"] = panels
        else:
            current.pop("panels", None)
        self.write(person, current)
        return Reply({"panels": panels})
