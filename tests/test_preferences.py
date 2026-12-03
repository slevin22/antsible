"""Each person's preferences file: panel layouts kept as YAML a person may also edit."""

# =============================================================================
# Imports
# =============================================================================

from http    import HTTPStatus
from pathlib import Path

from ansible_log_viewer.auth.identity  import Identity
from ansible_log_viewer.config.watcher import fingerprint
from ansible_log_viewer.preferences    import Preferences


# =============================================================================
# Tests
# =============================================================================

def test_panel_layouts_are_kept_per_person(tmp_path: Path) -> None:
    preferences = Preferences(tmp_path)
    sam, pat = Identity("pam", "sam"), Identity("ldap", "pat/../x")
    layout = {"run": {"sizes": {"summary": 320}, "order": {"frame": ["log", "map"]}}}
    assert preferences.set_panels(sam, None, {"panels": layout}).status == HTTPStatus.OK
    assert preferences.of(sam).body["panels"] == layout
    assert preferences.of(pat).body["panels"] == {}
    saved = tmp_path / "preferences" / "pam" / "sam.yml"
    assert "summary: 320" in saved.read_text() and saved.stat().st_mode & 0o777 == 0o600
    preferences.set_panels(pat, None, {"panels": layout})
    assert all(path.is_relative_to(tmp_path / "preferences") for path in tmp_path.rglob("*.yml"))
    preferences.set_panels(sam, None, {"panels": {}})
    assert preferences.of(sam).body["panels"] == {}


def test_hand_edits_are_read_and_bad_layouts_refused(tmp_path: Path) -> None:
    preferences = Preferences(tmp_path)
    (tmp_path / "preferences" / "local").mkdir(parents=True)
    hand_written = "panels:\n  home: { sizes: { a: 1 } }\n"
    (tmp_path / "preferences" / "local" / "local.yml").write_text(hand_written)
    assert preferences.of(None).body["panels"] == {"home": {"sizes": {"a": 1}}}
    for bad in ([1], {"Bad Page": {}}, {"run": {"x": object()}}):
        assert preferences.set_panels(None, None, {"panels": bad}).status == \
            HTTPStatus.UNPROCESSABLE_ENTITY


def test_preferences_do_not_reload_the_config(tmp_path: Path) -> None:
    (tmp_path / "orgs").mkdir()
    before = fingerprint(tmp_path)
    Preferences(tmp_path).set_panels(None, None, {"panels": {"run": {"sizes": {"a": 1}}}})
    assert fingerprint(tmp_path) == before


def test_accents_are_kept_per_organization(tmp_path: Path) -> None:
    preferences = Preferences(tmp_path)
    person = Identity("pam", "sam")
    assert preferences.set_accent(person, 0, {"org": "web", "accent": "#2F9E8F"}).status == 200
    assert preferences.set_accent(person, 0, {"org": "ops", "accent": "scheme"}).status == 200
    assert preferences.of(person).body["accents"] == {"web": "#2f9e8f", "ops": "scheme"}
    assert preferences.set_accent(person, 0, {"org": "web", "accent": "red"}).status == 422
    assert preferences.set_accent(person, 0, {"org": "web", "accent": ""}).status == 200
    assert preferences.of(person).body["accents"] == {"ops": "scheme"}
