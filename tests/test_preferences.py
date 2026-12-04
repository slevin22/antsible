"""Each person's preferences file: panel layouts kept as YAML a person may also edit."""

# =============================================================================
# Imports
# =============================================================================

from http    import HTTPStatus
from pathlib import Path

from antsible.auth.identity  import Identity
from antsible.config.watcher import fingerprint
from antsible.preferences    import Preferences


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


def test_options_are_checked_kept_and_put_back(tmp_path: Path) -> None:
    preferences = Preferences(tmp_path)
    sam = Identity("pam", "sam")
    chosen = {"vim_keys": True, "own_accents": ["#2f8f7a"],
              "host_columns": ["tier", "ansible_host"]}
    reply  = preferences.set_options(sam, None, {"options": chosen})
    assert reply.status == HTTPStatus.OK
    assert reply.body["options"] == chosen
    for wrong in ({"vim_keys": "yes"}, {"own_accents": ["red"]}, {"host_columns": ["a b"]},
                  {"nonsense": 1}, {}):
        refused = preferences.set_options(sam, None, {"options": wrong})
        assert refused.status == HTTPStatus.UNPROCESSABLE_ENTITY
    preferences.set_options(sam, None, {"options": {"vim_keys": None}})
    assert "vim_keys" not in preferences.of(sam).body["options"]


def test_hand_written_options_that_do_not_fit_are_not_sent(tmp_path: Path) -> None:
    preferences = Preferences(tmp_path)
    sam = Identity("pam", "sam")
    preferences.write(sam, {"options": {"vim_keys": "sometimes", "show_diff": True, "other": 1}})
    assert preferences.of(sam).body["options"] == {"show_diff": True}


def test_git_and_hidden_files_do_not_change_the_fingerprint(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "index").write_text("1")
    (tmp_path / "org.yml").write_text("a: 1\n")
    before = fingerprint(tmp_path)
    (tmp_path / ".git" / "index").write_text("22")
    (tmp_path / ".hidden").write_text("x")
    assert fingerprint(tmp_path) == before
    (tmp_path / "org.yml").write_text("a: 22\n")
    assert fingerprint(tmp_path) != before
