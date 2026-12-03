"""API tokens: made by a signed-in person at no more than their own level, shown once, kept
hashed; a bearer is its person, capped by the token, never a server administrator, and a
token cannot make tokens, sign in, or change secrets."""

# =============================================================================
# Imports
# =============================================================================

import json

from pathlib import Path
from typing  import Any

from antsible.auth.identity import Identity
from antsible.auth.tokens   import TokenStore

import test_route_access

from test_auth         import request
from test_route_access import cookie

# The same server and quick password hashing as the access test.
address       = test_route_access.address
quick_hashing = test_route_access.quick_hashing


# =============================================================================
# Helpers
# =============================================================================

def make(address: str, who: str, **body: Any) -> tuple[int, Any]:
    status, data, _ = request(f"{address}/api/tokens/create",
                              {"org": "web", "name": "deploy bot", "level": "view", "days": 30,
                               **body}, Cookie=who)
    return status, json.loads(data)


def bearer(address: str, path: str, secret: str, body: Any = None) -> int:
    headers = {"Authorization": f"Bearer {secret}"}
    if body is None:
        status, _, _ = request(f"{address}{path}", **headers)
    else:
        # Sent as a script would: no Origin and no page header.
        import urllib.request
        call = urllib.request.Request(f"{address}{path}", data=json.dumps(body).encode(),
                                      headers=headers)
        try:
            with urllib.request.urlopen(call, timeout=5) as answer:
                status = answer.status
        except urllib.error.HTTPError as error:
            status = error.code
    return status


# =============================================================================
# Tests
# =============================================================================

def test_a_token_is_kept_hashed_and_expires(tmp_path: Path) -> None:
    now = [1000.0]
    store = TokenStore(tmp_path, clock=lambda: now[0])
    token, secret = store.create(Identity("local", "sam"), "bot", "web", "run", [], 1)
    assert secret not in (tmp_path / "tokens.json").read_text()
    found = store.identify(secret)
    assert found is not None and found.scope is not None and found.scope.level == "run"
    assert store.identify(secret[:-1] + "x") is None and store.identify("Bearer junk") is None
    now[0] += 86401
    assert store.identify(secret) is None
    assert store.revoke(token.id) is not None and store.of(Identity("local", "sam")) == []


def test_tokens_carry_no_more_than_their_person(address: str) -> None:
    viewer, boss = cookie(address, "viewer"), cookie(address, "boss")
    status, body = make(address, viewer, level="run")
    assert status == 422 and "at most your own level" in body["error"]
    status, body = make(address, boss, level="admin", templates=["site/nope"])
    assert status == 422
    status, body = make(address, viewer)
    assert status == 201 and body["secret"].startswith("ant_")
    status, listed, _ = request(f"{address}/api/tokens", Cookie=viewer)
    assert [item["name"] for item in json.loads(listed)["tokens"]] == ["deploy bot"]
    assert "secret" not in listed.decode() and body["secret"] not in listed.decode()


def test_a_bearer_reads_as_its_person_but_cannot_do_peoples_things(address: str) -> None:
    _, body = make(address, cookie(address, "boss"), level="run")
    secret = body["secret"]
    assert bearer(address, "/api/templates?org=web", secret) == 200
    assert bearer(address, "/api/templates?org=web", "ant_" + "x" * 40) == 401
    assert bearer(address, "/api/settings", secret) in (401, 403, 404)
    assert bearer(address, "/api/tokens/create", secret,
                  {"org": "web", "name": "more", "level": "view", "days": 1}) == 403
    assert bearer(address, "/api/login", secret, {"method": "local", "username": "boss"}) == 403
    # Run, not edit: the config cannot be changed with it.
    assert bearer(address, "/api/config/save", secret,
                  {"path": "orgs/web/org.yml", "text": "name: Mine\n", "base": ""}) in (403, 404)


def test_a_revoked_token_stops_working(address: str) -> None:
    boss = cookie(address, "boss")
    _, body = make(address, boss)
    assert bearer(address, "/api/templates?org=web", body["secret"]) == 200
    status, _, _ = request(f"{address}/api/tokens/revoke", {"id": body["token"]["id"]},
                           Cookie=boss)
    assert status == 200
    assert bearer(address, "/api/templates?org=web", body["secret"]) == 401


def test_a_token_naming_templates_only_views_the_rest(tmp_path: Path) -> None:
    from antsible.access        import Thing, may
    from antsible.auth.identity import TokenScope
    from antsible.config.loader import load_config
    from test_config            import write
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", "name: Web\nmembers: [local:sam]\n"
                                    "grants:\n  - { to: local:sam, can: edit, on: all }\n")
    organization = load_config(root).organizations["web"]
    scope = TokenScope("t1", "bot", "web", "run", ("Site/Deploy",))
    bot   = Identity("local", "sam", frozenset(), scope)
    named = Thing("template", "Deploy", project="Site")
    other = Thing("template", "Patch", project="Site")
    assert may(organization, bot, "template.launch", named)
    assert not may(organization, bot, "config.edit", named)
    assert not may(organization, bot, "template.launch", other)
    assert may(organization, bot, "template.view", other)
    elsewhere = Identity("local", "sam", frozenset(), TokenScope("t2", "bot", "data", "run"))
    assert not may(organization, elsewhere, "template.view", named)


def test_only_an_edit_token_changes_secrets(tmp_path: Path) -> None:
    from antsible.activity           import ActivityLog
    from antsible.auth.identity      import TokenScope
    from antsible.config.watcher     import ConfigWatcher
    from antsible.routes.credentials import CredentialRoutes
    from antsible.routes.orgs        import OrgRoutes
    from antsible.vault.store        import Vault
    from antsible.vault.master       import create_key_file, load_master_key
    from test_config                 import write
    from test_routes_orgs            import FakeAuth
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", "name: Web\nmembers: [local:sam]\n"
                                    "grants:\n  - { to: local:sam, can: admin, on: all }\n")
    write(root, "orgs/web/credentials.yml", "credentials:\n  api: { kind: token }\n")
    auth: Any = FakeAuth()
    orgs  = OrgRoutes(ConfigWatcher(root), ActivityLog(tmp_path / "state"), auth)
    create_key_file(tmp_path / "master.key")
    vault = Vault(tmp_path / "state", load_master_key(tmp_path / "master.key"))
    credentials = CredentialRoutes(orgs, vault)
    body  = {"org": "web", "name": "api", "values": {"token": "a-long-enough-secret"}}
    run   = Identity("local", "sam", frozenset(), TokenScope("t1", "bot", "web", "run"))
    edit  = Identity("local", "sam", frozenset(), TokenScope("t2", "bot", "web", "edit"))
    assert credentials.set_secret(run, None, body).status in (403, 404)
    assert credentials.set_secret(edit, None, body).status == 200
    assert credentials.remove_secret(edit, None, {"org": "web", "name": "api"}).body["removed"]


def test_a_token_ends_with_its_account_and_carries_no_groups(tmp_path: Path) -> None:
    """A token speaks for its person as they are now. A local account deleted or switched off,
    given a temporary password, or signed out everywhere takes its tokens with it; a token is
    refused while its person no longer passes the access rules; and since groups cannot be
    asked again without the person, a token never acts through a group."""
    from antsible.auth.service import AuthService
    from test_route_access     import GOOD, ROOT
    auth = AuthService(tmp_path / "config", loopback_only=True, state_dir=tmp_path / "state")
    auth.change_settings({"access": {"require_sign_in": True, "admins": ["local:root"],
                                     "allow": ["local:*", "ldap:@ops"]},
                          "local": {"enabled": True}}, ROOT)
    for name in ("sam", "pat", "lee", "kim"):
        auth.accounts.save(name, name.title(), "", False)
        auth.accounts.set_password(name, GOOD, must_change=False)
    store = TokenStore(tmp_path / "state")
    auth.connect_tokens(store)
    made = {name: store.create(Identity("local", name, frozenset({"ops"})), "bot", "web",
                               "view", [], 30)[1] for name in ("sam", "pat", "lee", "kim")}
    found = store.identify(made["sam"])
    assert found is not None and found.groups == frozenset()

    auth.accounts.save("sam", "Sam", "", True)                 # switched off
    assert store.identify(made["sam"]) is None
    auth.accounts.delete("pat")                                # deleted
    assert store.identify(made["pat"]) is None
    auth.set_temporary_password("lee", ROOT)                   # an administrator's reset
    assert store.identify(made["lee"]) is None and store.of(Identity("local", "lee")) == []
    auth.end_sessions_of(Identity("local", "kim"))             # signed out everywhere
    assert store.identify(made["kim"]) is None and store.of(Identity("local", "kim")) == []

    # Someone the access rules let in only through a group cannot use a token.
    ldap = store.create(Identity("ldap", "ann", frozenset({"ops"})), "bot", "web", "view", [], 30)
    assert store.identify(ldap[1]) is None
