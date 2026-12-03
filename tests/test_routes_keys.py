"""Key routes: secrets go in, never come out, and only from people allowed to change them."""

# =============================================================================
# Imports
# =============================================================================

import json

from http    import HTTPStatus
from pathlib import Path
from typing  import Any

import pytest

from antsible.activity       import ActivityLog
from antsible.auth.identity  import Identity
from antsible.config.watcher import ConfigWatcher
from antsible.routes.keys    import KeyRoutes
from antsible.routes.orgs    import OrgRoutes
from antsible.vault.master   import create_key_file, load_master_key
from antsible.vault.store    import Vault

from test_config     import write
from test_routes_orgs import FakeAuth


# =============================================================================
# Constants
# =============================================================================

ORG = """\
name: Web team
members: [pam:sam, pam:viewer, pam:boss]
grants:
  - to: pam:boss
    can: admin
    on: all
  - to: pam:sam
    can: edit
    on: keys
  - to: pam:viewer
    can: view
    on: keys
"""

KEYS = """\
keys:
  deploy:
    kind: ssh
    description: Deploy user
  db:
    kind: password
    stored: env:DB_PASSWORD
"""

SAM     = Identity("pam", "sam")
VIEWER  = Identity("pam", "viewer")
BOSS    = Identity("pam", "boss")
SECRET  = "-----BEGIN OPENSSH PRIVATE KEY-----canary"
FRESH   = 60.0
STALE   = 3600.0


# =============================================================================
# Helpers
# =============================================================================

def routes(tmp_path: Path, has_key: bool = True) -> tuple[KeyRoutes, Vault]:
    root = tmp_path / "antsible.d"
    write(root, "orgs/web-team/org.yml", ORG)
    write(root, "orgs/web-team/keys.yml", KEYS)
    auth: Any = FakeAuth()
    master    = None
    if has_key:
        create_key_file(tmp_path / "master.key")
        master = load_master_key(tmp_path / "master.key")
    vault = Vault(tmp_path / "state", master)
    orgs  = OrgRoutes(ConfigWatcher(root), ActivityLog(tmp_path / "state"), auth)
    return KeyRoutes(orgs, vault), vault


def ssh_key(values: dict[str, str] | None = None) -> dict[str, Any]:
    return {"org": "web-team", "name": "deploy", "values": values or {"private_key": SECRET}}


# =============================================================================
# Tests
# =============================================================================

def test_keys_are_listed_with_what_they_need_and_never_a_value(tmp_path: Path) -> None:
    keys, _ = routes(tmp_path)
    assert keys.set_secret(SAM, FRESH, ssh_key()).status == HTTPStatus.OK

    listed = keys.keys_of(SAM, "web-team").body
    assert SECRET not in json.dumps(listed)
    deploy, = (key for key in listed["keys"] if key["name"] == "deploy")
    assert deploy["needs"] == ["private_key"]
    assert deploy["set"]["fields"] == ["private_key"]
    assert deploy["can_change"]
    assert not next(key for key in listed["keys"] if key["name"] == "db")["can_change"]


def test_only_people_who_may_edit_a_key_change_it_and_refusals_are_recorded(tmp_path: Path) -> None:
    keys, vault = routes(tmp_path)
    assert keys.set_secret(VIEWER, FRESH, ssh_key()).status == HTTPStatus.NOT_FOUND
    assert not keys.keys_of(VIEWER, "web-team").body["keys"][0]["can_change"]
    assert vault.of("web-team").list() == []
    assert ActivityLog(tmp_path / "state").latest("web-team")[0]["action"] == "refused"


def test_changing_a_secret_needs_a_recent_sign_in(tmp_path: Path) -> None:
    keys, _ = routes(tmp_path)
    for age in (STALE, None):
        reply = keys.set_secret(SAM, age, ssh_key())
        assert reply.status == HTTPStatus.FORBIDDEN
        assert reply.body["sign_in_again"]


@pytest.mark.parametrize(("values", "words"), [
    ({"passphrase": "x"},                         "needs private_key"),
    ({"private_key": SECRET, "password": "x"},    "no field password"),
    ({"private_key": 5},                          "must be text"),
])
def test_values_must_fit_the_kind_of_key(tmp_path: Path, values: dict[str, Any],
                                         words: str) -> None:
    keys, _ = routes(tmp_path)
    reply = keys.set_secret(SAM, FRESH, ssh_key(values))
    assert reply.status == HTTPStatus.UNPROCESSABLE_ENTITY
    assert words in reply.body["error"]


def test_keys_stored_elsewhere_and_a_closed_vault_take_no_secrets(tmp_path: Path) -> None:
    keys, _ = routes(tmp_path)
    elsewhere = {"org": "web-team", "name": "db", "values": {"password": "x"}}
    reply     = keys.set_secret(SAM, FRESH, elsewhere)
    assert reply.status == HTTPStatus.CONFLICT

    closed, _ = routes(tmp_path / "closed", has_key=False)
    assert closed.set_secret(SAM, FRESH, ssh_key()).status == HTTPStatus.CONFLICT
    assert not closed.keys_of(SAM, "web-team").body["vault"]["open"]


def test_the_activity_log_records_changes_without_values(tmp_path: Path) -> None:
    keys, vault = routes(tmp_path)
    keys.set_secret(SAM, FRESH, ssh_key())
    removed = keys.remove_secret(SAM, FRESH, {"org": "web-team", "name": "deploy"})
    assert removed.body == {"removed": True}
    actions = [entry["action"] for entry in ActivityLog(tmp_path / "state").latest("web-team")]
    assert actions[:2] == ["key.removed", "key.set"]
    log = (tmp_path / "state" / "orgs" / "web-team" / "activity.jsonl").read_text()
    assert SECRET not in log
    assert vault.of("web-team").list() == []


def test_short_or_common_secrets_are_refused(tmp_path: Path) -> None:
    keys, _ = routes(tmp_path)
    refused = keys.set_secret(SAM, FRESH, ssh_key({"private_key": SECRET, "passphrase": "abc"}))
    assert refused.status == HTTPStatus.UNPROCESSABLE_ENTITY
    assert "8 characters" in refused.body["error"] and "passphrase" in refused.body["error"]
    for weak in ("Password123", "aaaaaaaaaa", "abababab"):
        common = keys.set_secret(SAM, FRESH, ssh_key({"private_key": SECRET, "passphrase": weak}))
        assert "everyone tries first" in common.body["error"], weak
    # A user name is not a secret, so a short one is fine.
    kept = keys.set_secret(SAM, FRESH, ssh_key({"private_key": SECRET, "username": "bob"}))
    assert kept.status == HTTPStatus.OK, kept.body


def test_a_secret_inside_a_host_name_is_saved_with_a_warning_naming_no_host(tmp_path: Path) -> None:
    keys, _ = routes(tmp_path)
    keys.host_names = lambda _organization: {"web-Hunter22-01", "db1"}
    reply = keys.set_secret(SAM, FRESH, ssh_key({"private_key": "hunter22"}))
    assert reply.status == HTTPStatus.OK
    assert "easy to guess" in reply.body["warning"] and "web-" not in reply.body["warning"]
    plain = keys.set_secret(SAM, FRESH, ssh_key({"private_key": SECRET}))
    assert "warning" not in plain.body


def test_a_secret_people_type_every_day_is_refused_unless_an_admin_insists(tmp_path: Path) -> None:
    keys, vault = routes(tmp_path)
    keys.group_names = lambda _organization: {"production-web", "staging"}
    refused = keys.set_secret(SAM, FRESH, ssh_key({"private_key": "Production-Web"}))
    assert refused.status == HTTPStatus.UNPROCESSABLE_ENTITY
    assert refused.body["code"] == "routine-secret" and refused.body["may_override"] is False
    insisted = keys.set_secret(SAM, FRESH, {**ssh_key({"private_key": "production-web"}),
                                            "override": True})
    assert insisted.status == HTTPStatus.UNPROCESSABLE_ENTITY

    boss = keys.set_secret(BOSS, FRESH, ssh_key({"private_key": "production-web"}))
    assert boss.body["may_override"] is True and "anyway" in boss.body["error"]
    kept = keys.set_secret(BOSS, FRESH, {**ssh_key({"private_key": "production-web"}),
                                         "override": True})
    assert kept.status == HTTPStatus.OK
    assert [info.name for info in vault.of("web-team").list()] == ["deploy"]
