"""The Guide's config file reference names every setting each kind of file takes, and every server
setting, so nothing the schema accepts goes undocumented."""

# =============================================================================
# Imports
# =============================================================================

import re

from pathlib import Path

import pytest

from antsible.auth.settings import FIELDS
from antsible.preferences   import OPTIONS

from test_examples import SPECS, settings_in


# =============================================================================
# Constants
# =============================================================================

PAGE = Path(__file__).resolve().parents[1] / "antsible/web/guide/config-reference.md"


# =============================================================================
# Helpers
# =============================================================================

def named(text: str, name: str) -> bool:
    """Whether a setting is named in code in the page: `name`, or in a path such as `a.name.b`."""
    return re.search(rf"`(?:[^`\n]*[.>])?{re.escape(name)}(?:\.[^`\n]*)?`", text) is not None


# =============================================================================
# Tests
# =============================================================================

@pytest.mark.parametrize("kind", SPECS)
def test_every_setting_of_every_file_is_in_the_reference(kind: str) -> None:
    text    = PAGE.read_text(encoding="utf-8")
    missing = sorted(name for name in settings_in(SPECS[kind][0]) if not named(text, name))
    assert missing == []


def test_every_server_setting_and_preference_is_in_the_reference() -> None:
    text    = PAGE.read_text(encoding="utf-8")
    missing = [f"{section}.{name}" for section, fields in FIELDS.items() for name in fields
               if f"`{section}.{name}`" not in text]
    missing += [name for name in OPTIONS if f"`options.{name}`" not in text]
    assert missing == []
