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

from http    import HTTPStatus
from pathlib import Path
from typing  import Any

import yaml

from ansible_log_viewer.auth.identity     import Identity
from ansible_log_viewer.auth_routes       import Reply, problem
from ansible_log_viewer.config.schema     import Plain
from ansible_log_viewer.config.yaml_lines import YamlProblem, read_yaml


# =============================================================================
# Constants
# =============================================================================

FOLDER       = "preferences"
MAX_BYTES    = 64 * 1024
LOCAL_PERSON = ("local", "local")
SAFE_NAME    = re.compile(r"[^A-Za-z0-9_.@-]")
PAGE_NAME    = re.compile(r"^[a-z][a-z0-9-]{0,40}$")
ORG_NAME     = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
ACCENT       = re.compile(r"^#[0-9a-fA-F]{6}$")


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
        return Reply({"panels": found.get("panels", {}),
                      "accents": accents if isinstance(accents, dict) else {}})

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
