"""Sign-in, sessions, access rules, and settings, without external servers."""

# =============================================================================
# Imports
# =============================================================================

import json
import logging
import stat
import threading
import urllib.error
import urllib.request

from collections.abc import Iterator
from email.message   import Message
from pathlib         import Path
from typing          import Any

import pytest

from conftest import org_routes

from antsible.auth          import service as service_module
from antsible.auth.identity import Identity, SignInFailed, rule_matches
from antsible.auth.service  import AuthService, TooManyAttempts
from antsible.auth.sessions import MAX_FAILURES, SessionStore
from antsible.auth.settings import InvalidSettings, defaults, merged, validate
from antsible.request_info  import describe
from antsible.routes.auth   import own_page
from antsible.runs          import RunStore
from antsible.server        import AntsibleServer


# =============================================================================
# Constants
# =============================================================================

PASSWORD = "right password"
SIGN_IN  = {
    "access": {"require_sign_in": True, "admins": ["pam:root"], "allow": ["pam:@ops"]},
    "pam"   : {"enabled": True},
}


# =============================================================================
# Fixtures and helpers
# =============================================================================

def fake_pam(_settings: dict[str, Any], username: str, password: str) -> Identity:
    if password != PASSWORD:
        raise SignInFailed("wrong")
    return Identity("pam", username, frozenset({"ops"} if username == "olga" else ()))


@pytest.fixture
def auth(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AuthService:
    monkeypatch.setitem(service_module.PASSWORDS, "pam", fake_pam)
    auth = AuthService(tmp_path / "config")
    auth.change_settings(SIGN_IN, Identity("setup", "setup"))
    return auth


@pytest.fixture
def address(tmp_path: Path, auth: AuthService) -> Iterator[str]:
    server = AntsibleServer(("127.0.0.1", 0), RunStore(tmp_path), auth, org_routes(tmp_path, auth))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


class Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_: Any, **__: Any) -> None:
        return None


def request(url: str, body: Any = None, **headers: str) -> tuple[int, Any, Message]:
    origin = "/".join(url.split("/")[:3])
    sent   = {"Origin": origin, "X-Antsible": "1"} if body is not None else {}
    data   = json.dumps(body).encode() if body is not None else None
    sent  |= {name.replace("_", "-"): value for name, value in headers.items()}
    call   = urllib.request.Request(url, data=data, headers=sent)
    try:
        with urllib.request.build_opener(Stay).open(call, timeout=5) as response:
            return response.status, response.read(), response.headers
    except urllib.error.HTTPError as error:
        return error.code, error.read(), error.headers


def cookie_for(address: str, username: str) -> str:
    status, _, headers = request(f"{address}/api/login", {
        "method": "pam", "username": username, "password": PASSWORD})
    assert status == 200
    return headers["Set-Cookie"].split(";")[0]


def setup_code(auth: AuthService) -> str:
    return auth._setup_code


# =============================================================================
# Tests: access rules
# =============================================================================

@pytest.mark.parametrize(("rule", "expected"), [
    ("pam:sam", True), ("pam:@ops", True), ("pam:*", True),
    ("ldap:sam", False), ("oidc:*", False), ("pam:ops", False), ("pam:@sam", False),
    ("sam", False), ("pam:SAM", False),
])
def test_rules_match_only_their_own_method_and_kind(rule: str, expected: bool) -> None:
    assert rule_matches(rule, Identity("pam", "sam", frozenset({"ops"}))) is expected


def test_directory_names_ignore_capitals() -> None:
    sam = Identity("ldap", "Sam", frozenset({"Antsible Admins"}))
    assert rule_matches("ldap:sam", sam)
    assert rule_matches("ldap:@antsible admins", sam)


def test_a_user_named_like_a_group_rule_gains_nothing() -> None:
    assert not rule_matches("pam:@ops", Identity("pam", "@ops"))


def test_rules_apply_to_sessions_already_open(auth: AuthService) -> None:
    olga = auth.identify(auth.sign_in("pam", "olga", PASSWORD, "c"))
    assert auth.may_view(olga)
    auth.change_settings({"access": {"allow": []}}, Identity("setup", "setup"))
    assert not auth.may_view(olga)


# =============================================================================
# Tests: what needs sign-in
# =============================================================================

@pytest.mark.parametrize("path", ["/api/runs", "/api/runs/x/state", "/api/runs/x/log", "/api/x"])
def test_run_data_needs_sign_in(address: str, path: str) -> None:
    assert request(address + path)[0] == 401


@pytest.mark.parametrize(("path", "location"), [
    ("/", "/login.html"),
    ("/?org=web", "/login.html?next=%3Forg%3Dweb"),
    ("/log.html?id=r1&org=web", "/login.html?next=log.html%3Fid%3Dr1%26org%3Dweb"),
])
def test_pages_lead_to_sign_in_and_back(address: str, path: str, location: str) -> None:
    status, _, headers = request(address + path)
    assert (status, headers["Location"]) == (302, location)


@pytest.mark.parametrize(("address", "kept"), [
    ("runs.html?org=web#queue", "runs.html?org=web#queue"),
    ("environments.html#environments/tools", "environments.html#environments/tools"),
    ("?org=web", "?org=web"),
    ("https://elsewhere.example/", ""),
    ("//elsewhere.example/x.html", ""),
    ("/etc/passwd", ""),
    ("../settings.json", ""),
    ("javascript:alert(1)", ""),
])
def test_signing_in_returns_only_to_antsibles_own_pages(address: str, kept: str) -> None:
    assert own_page(address) == kept


def test_a_viewer_can_read_runs_but_not_settings(address: str) -> None:
    cookie = cookie_for(address, "olga")
    assert request(f"{address}/api/runs",     Cookie=cookie)[0] == 200
    assert request(f"{address}/api/settings", Cookie=cookie)[0] == 403
    assert request(f"{address}/api/settings", {}, Cookie=cookie)[0] == 401
    assert request(f"{address}/api/settings/test", {"method": "ldap"}, Cookie=cookie)[0] == 401


def test_an_account_no_rule_covers_is_refused(address: str) -> None:
    assert request(f"{address}/api/login", {
        "method": "pam", "username": "stranger", "password": PASSWORD})[0] == 401


def test_signing_out_ends_the_session_on_the_server(address: str) -> None:
    cookie = cookie_for(address, "olga")
    assert request(f"{address}/api/logout", {}, Cookie=cookie)[0] == 200
    assert request(f"{address}/api/runs", Cookie=cookie)[0] == 401


def test_an_expired_session_is_refused() -> None:
    store = SessionStore()
    assert store.find(store.create(Identity("pam", "sam"), -1)) is None


# =============================================================================
# Tests: requests
# =============================================================================

@pytest.mark.parametrize("headers", [
    {"Origin": "https://evil.test"}, {"Origin": "null"}, {"X_Antsible": ""},
])
def test_changes_from_other_sites_are_refused(address: str, headers: dict[str, str]) -> None:
    body = {"method": "pam", "username": "olga", "password": PASSWORD}
    assert request(f"{address}/api/login", body, **headers)[0] == 403


def test_sign_in_over_plain_http_is_allowed_and_said(address: str) -> None:
    # HTTPS is the default; when someone turns it off, the sign-in page warns instead of
    # refusing, so the session says whether the connection is encrypted.
    status, body, _ = request(f"{address}/api/session", X_Forwarded_For="10.0.0.9")
    assert status == 200 and json.loads(body)["secure"] is False
    body = {"method": "pam", "username": "olga", "password": "wrong"}
    assert request(f"{address}/api/login", body, X_Forwarded_For="10.0.0.9")[0] == 401


def headers_of(**values: str) -> Message:
    message = Message()
    for name, value in values.items():
        message[name.replace("_", "-")] = value
    return message


def test_forwarding_headers_count_only_from_a_trusted_proxy() -> None:
    headers = headers_of(Host="a.test", X_Forwarded_Proto="https",
                         X_Forwarded_For="6.6.6.6, 7.7.7.7")
    trusted = describe("10.0.0.2", headers, False, ["10.0.0.2"])
    other   = describe("10.0.0.3", headers, False, ["10.0.0.2"])
    assert (trusted.secure, trusted.client) == (True,  "7.7.7.7")
    assert (other.secure,   other.client)   == (False, "10.0.0.3")


def test_a_rebound_name_is_not_local() -> None:
    assert not describe("127.0.0.1", headers_of(Host="evil.test:8765"), False, []).secure
    assert describe("127.0.0.1", headers_of(Host="localhost:8765"), False, []).secure


def test_session_cookies_are_out_of_reach_of_scripts_and_plain_http() -> None:
    info = describe("10.0.0.9", headers_of(Host="a.test"), True, [])
    for part in ("__Host-antsible=", "HttpOnly", "SameSite=Lax", "Secure", "Path=/"):
        assert part in info.set_session("t", 60)


# =============================================================================
# Tests: guessing
# =============================================================================

def test_guessing_is_paused_even_for_the_right_password(auth: AuthService) -> None:
    for _ in range(MAX_FAILURES):
        with pytest.raises(SignInFailed):
            auth.sign_in("pam", "olga", "guess", "c")
    with pytest.raises(TooManyAttempts):
        auth.sign_in("pam", "olga", PASSWORD, "elsewhere")


def test_successful_sign_ins_are_not_counted(auth: AuthService) -> None:
    for _ in range(MAX_FAILURES + 5):
        auth.sign_in("pam", "olga", PASSWORD, "c")


def test_the_setup_code_works_once_and_only_while_no_administrator_exists(
        tmp_path: Path, auth: AuthService, caplog: pytest.LogCaptureFixture) -> None:
    from antsible.auth.service import CODE_FILE, write_setup_code
    # A first run's code (made before the fixture named pam:root an administrator) stops
    # working once an administrator exists, and the sign-in page is told no code is active.
    with pytest.raises(SignInFailed):
        auth.use_setup_code(setup_code(auth), "c")
    assert not auth.setup_code_active()
    # On the server, ``antsible-server setup-code`` makes one that works once, and is never
    # logged.
    caplog.set_level(logging.DEBUG)
    code, _ = write_setup_code(tmp_path / "config")
    assert auth.setup_code_active()
    assert auth.is_admin(auth.identify(auth.use_setup_code(code, "c")))
    assert code not in caplog.text
    with pytest.raises(SignInFailed):
        auth.use_setup_code(code, "c")
    # One that has expired never works.
    code, _ = write_setup_code(tmp_path / "config")
    kept = json.loads((tmp_path / "config" / CODE_FILE).read_text())
    (tmp_path / "config" / CODE_FILE).write_text(json.dumps({**kept, "expires": 1}))
    assert not auth.setup_code_active()
    with pytest.raises(SignInFailed):
        auth.use_setup_code(code, "c")


def test_a_fresh_install_makes_a_code_and_drops_it_once_an_administrator_exists(
        tmp_path: Path) -> None:
    fresh = AuthService(tmp_path / "fresh")
    assert fresh.setup_code_active() and not fresh.has_admin()
    fresh.accounts.save("admin", "Admin", "", False)
    assert fresh.has_admin() and not fresh.setup_code_active()


def test_passwords_are_never_logged(auth: AuthService, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    with pytest.raises(SignInFailed):
        auth.sign_in("pam", "olga", "mistyped-password", "c")
    assert "mistyped-password" not in caplog.text


# =============================================================================
# Tests: settings
# =============================================================================

# Sign-in is required by default, with local accounts and local:admin; these undo that.
LOGIN_ONLY = {"access": {"require_sign_in": True}, "local": {"enabled": False}}


@pytest.mark.parametrize(("update", "expected"), [
    (LOGIN_ONLY,                                                      "enabled sign-in method"),
    ({**SIGN_IN, "access": {"require_sign_in": True, "admins": []}},  "needs an admin"),
    ({"access": {"admins": ["pam:*"]}},                               "everyone an admin"),
    ({"access": {"allow": ["sam"]}},                                  "not a rule"),
    ({"https": {"trusted_proxies": ["proxy"]}},                       "not an IP address"),
    ({"https": {"certificate": "/x"}},                                "both the certificate"),
    ({"pam": {"service": "../passwd"}},                               "plain file name"),
    ({"ldap": {"enabled": True, "url": "ldap://d", "user_base": "x"}}, "unencrypted"),
    ({"ldap": {"enabled": True, "url": "ldaps://d", "user_base": "x",
               "user_filter": "(uid=x)"}},                            "{username}"),
    ({"oidc": {"enabled": True, "issuer": "http://idp.test", "client_id": "c"}}, "https://"),
    ({"oidc": {"enabled": True, "issuer": "https://idp.test"}},       "client ID"),
    ({"access": {"session_hours": 0}},                                "from 1 to"),
    ({"access": {"session_hours": True}},                             "must be int"),
    ({"other": {}},                                                   "Unknown section"),
])
def test_unsafe_or_unusable_settings_are_refused(update: Any, expected: str) -> None:
    with pytest.raises(InvalidSettings, match=expected.replace("{", r"\{")):
        validate(merged(defaults(), update))


def test_sign_in_may_be_required_without_https() -> None:
    plain = {**SIGN_IN, "https": {"self_signed": False}}
    validate(merged(defaults(), plain))
    validate(merged(defaults(), SIGN_IN))


def test_a_self_signed_certificate_is_made_once_and_names_this_host(tmp_path: Path) -> None:
    import ssl
    from antsible.auth.settings import tls_context
    context = tls_context(defaults(), tmp_path)
    assert isinstance(context, ssl.SSLContext)
    certificate = (tmp_path / "tls" / "self-signed-certificate.pem").read_text()
    key         = tmp_path / "tls" / "self-signed-key.pem"
    assert "BEGIN CERTIFICATE" in certificate and oct(key.stat().st_mode & 0o777) == "0o600"
    tls_context(defaults(), tmp_path)
    assert (tmp_path / "tls" / "self-signed-certificate.pem").read_text() == certificate
    assert tls_context(merged(defaults(), {"https": {"self_signed": False}}), tmp_path) is None


def test_a_new_install_serves_a_self_signed_certificate(tmp_path: Path) -> None:
    from antsible.auth.settings import schema
    fresh = AuthService(tmp_path)
    assert fresh.settings["https"]["self_signed"] is True
    assert not (tmp_path / "settings.json").exists()
    https = next(section for section in schema() if section["id"] == "https")
    shown = next(field for field in https["fields"] if field["id"] == "self_signed")
    assert shown["default"] is True


def test_secrets_are_never_sent_back_and_survive_saving(address: str, auth: AuthService) -> None:
    auth.change_settings({"oidc": {"client_secret": "s3cret-value"}}, Identity("setup", "setup"))
    cookie       = cookie_for(address, "root")
    _, body, _   = request(f"{address}/api/settings", Cookie=cookie)
    values       = json.loads(body)["values"]
    assert b"s3cret-value" not in body
    assert values["oidc"]["client_secret"] is True

    values["oidc"]["client_secret"] = None
    values["ldap"]["bind_password"] = None
    assert request(f"{address}/api/settings", values, Cookie=cookie)[0] == 200
    assert auth.settings["oidc"]["client_secret"] == "s3cret-value"


def test_settings_are_private_and_survive_a_restart(tmp_path: Path, auth: AuthService) -> None:
    path = tmp_path / "config" / "settings.json"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    again = AuthService(tmp_path / "config")
    assert again.settings["access"]["require_sign_in"] is True


def test_settings_with_renamed_values_still_load(tmp_path: Path) -> None:
    (tmp_path / "settings.json").write_text('{"display": {"view": "tasks"}}')
    assert AuthService(tmp_path).settings["display"]["view"] == "log"


def test_damaged_settings_stop_the_server_instead_of_opening_it(tmp_path: Path) -> None:
    (tmp_path / "settings.json").write_text("{")
    with pytest.raises(InvalidSettings):
        AuthService(tmp_path)


def test_a_session_left_unused_ends_and_one_in_use_goes_on(monkeypatch: pytest.MonkeyPatch) -> None:
    from antsible.auth import sessions as sessions_module
    clock = [1000.0]
    monkeypatch.setattr(sessions_module.time, "monotonic", lambda: clock[0])
    store = sessions_module.SessionStore()
    busy  = store.create(Identity("pam", "sam"), 8 * 3600, idle=600)
    quiet = store.create(Identity("pam", "pat"), 8 * 3600, idle=600)
    forever = store.create(Identity("pam", "kim"), 8 * 3600)
    for _ in range(5):
        clock[0] += 400                     # Each use is within the idle time of the last.
        assert store.find(busy) is not None
    assert store.find(quiet) is None        # 2,000 seconds unused.
    assert store.find(forever) is not None  # No idle limit, and well within its eight hours.


def test_plain_http_counts_as_safe_only_on_this_machine() -> None:
    from antsible.auth.settings import is_safe_url
    assert is_safe_url("https://antsible.example.com")
    assert is_safe_url("http://localhost:8765")
    assert is_safe_url("http://lab.localhost:8765")
    assert not is_safe_url("http://antsible.example.com")
    assert not is_safe_url("http://localhost.example.com")
