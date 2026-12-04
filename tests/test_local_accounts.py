"""Local accounts: hashed passwords, NIST rules, temporary passwords, reset links and email."""

# =============================================================================
# Imports
# =============================================================================

import json
import stat
import threading

from collections.abc import Iterator
from pathlib         import Path
from typing          import Any

import pytest

from conftest import org_routes

from antsible.auth          import local as local_module
from antsible.auth          import mail as mail_module
from antsible.auth.identity import Identity, MethodUnavailable, SignInFailed
from antsible.auth.local    import (AccountProblem, hash_password, password_matches,
                                    password_problem)
from antsible.auth.service  import AuthService
from antsible.auth.settings import InvalidSettings
from antsible.runs          import RunStore
from antsible.server        import AntsibleServer

from test_auth import request


# =============================================================================
# Constants
# =============================================================================

GOOD = "tidal heron quietly sings"
ROOT = Identity("setup", "setup")
SETTINGS = {
    "access": {"require_sign_in": True, "admins": ["local:root"], "allow": ["local:*"]},
    "local" : {"enabled": True},
    "https" : {"public_url": "https://antsible.example.com"},
    "smtp"  : {"enabled": True, "host": "smtp.example.com", "sender": "antsible@example.com"},
}


# =============================================================================
# Helpers
# =============================================================================

@pytest.fixture(autouse=True)
def quick_hashing(monkeypatch: pytest.MonkeyPatch) -> None:
    """The real cost takes a third of a second a hash; tests use a lower one."""
    monkeypatch.setattr(local_module, "SCRYPT_N", 2 ** 10)


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, str]]:
    outbox: list[dict[str, str]] = []
    monkeypatch.setattr(mail_module, "send", lambda _settings, to, subject, text:
                        outbox.append({"to": to, "subject": subject, "text": text}))
    return outbox


@pytest.fixture
def auth(tmp_path: Path) -> AuthService:
    auth = AuthService(tmp_path / "config", state_dir=tmp_path / "state")
    auth.change_settings(SETTINGS, ROOT)
    auth.accounts.save("root", "Root", "root@example.com", False)
    auth.accounts.set_password("root", GOOD, must_change=False)
    auth.accounts.save("sam", "Sam", "sam@example.com", False)
    return auth


@pytest.fixture
def address(tmp_path: Path, auth: AuthService) -> Iterator[str]:
    server = AntsibleServer(("127.0.0.1", 0), RunStore(tmp_path), auth, org_routes(tmp_path, auth))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


def sign_in(address: str, username: str, password: str) -> str:
    status, body, headers = request(f"{address}/api/login", {
        "method": "local", "username": username, "password": password})
    assert status == 200, body
    return headers["Set-Cookie"].split(";")[0]


# =============================================================================
# Tests
# =============================================================================

def test_passwords_are_salted_scrypt_hashes() -> None:
    first, second = hash_password(GOOD), hash_password(GOOD)
    assert first != second and first.startswith("scrypt$")
    assert password_matches(GOOD, first)
    assert not password_matches(GOOD + "x", first)
    assert not password_matches(GOOD, "garbage")


@pytest.mark.parametrize(("password", "message"), [
    ("short words", "at least 15"),
    ("aaaaaaaaaaaaaaaaaaa", "too common"),
    ("passwordpassword", "too common"),
    ("hello sam my good friend", "contain the username"),
])
def test_weak_passwords_are_refused(password: str, message: str) -> None:
    found = password_problem(password, "sam")
    assert found is not None and message in found


def test_accounts_are_kept_privately_and_never_show_a_hash(tmp_path: Path,
                                                           auth: AuthService) -> None:
    store = tmp_path / "state" / "auth" / "accounts.json"
    assert stat.S_IMODE(store.stat().st_mode) == 0o600
    assert GOOD not in store.read_text()
    view = auth.accounts.get("root").view()
    assert "password" not in view and view["has_password"]
    assert not (tmp_path / "config" / "accounts.json").exists()


def test_signing_in_checks_the_password_and_the_account(auth: AuthService) -> None:
    assert auth.accounts.authenticate(None, "Root", GOOD) == Identity("local", "root")
    for name, password in (("root", "wrong password here"), ("nobody", GOOD), ("sam", GOOD)):
        with pytest.raises(SignInFailed):
            auth.accounts.authenticate(None, name, password)
    auth.accounts.save("root", "Root", "", True)
    with pytest.raises(SignInFailed):
        auth.accounts.authenticate(None, "root", GOOD)


def test_a_temporary_password_must_be_changed_before_anything_else(address: str,
                                                                   auth: AuthService) -> None:
    temporary = auth.set_temporary_password("sam", ROOT)
    assert password_problem(temporary, "sam") is None
    cookie = sign_in(address, "sam", temporary)
    status, body, _ = request(f"{address}/api/session", Cookie=cookie)
    assert json.loads(body)["mustChangePassword"] is True
    assert request(f"{address}/api/runs", Cookie=cookie)[0] == 401
    status, body, _ = request(f"{address}/api/account/password",
                              {"current": temporary, "password": GOOD}, Cookie=cookie)
    assert status == 200, body
    assert request(f"{address}/api/runs", Cookie=cookie)[0] == 200


def test_changing_a_password_signs_out_the_other_browsers(address: str) -> None:
    first  = sign_in(address, "root", GOOD)
    second = sign_in(address, "root", GOOD)
    newer  = "a different long passphrase"
    status, _, _ = request(f"{address}/api/account/password",
                           {"current": GOOD, "password": newer}, Cookie=first)
    assert status == 200
    assert request(f"{address}/api/runs", Cookie=first)[0] == 200
    assert request(f"{address}/api/runs", Cookie=second)[0] == 401
    status, body, _ = request(f"{address}/api/account/password",
                              {"current": "not it at all, sorry", "password": GOOD}, Cookie=first)
    assert status == 422 and b"not right" in body


def test_a_reset_link_works_once_and_reveals_nothing(address: str, auth: AuthService,
                                                     sent: list[dict[str, str]]) -> None:
    for name in ("sam", "nobody"):
        status, body, _ = request(f"{address}/api/password/forgot", {"username": name})
        assert status == 200 and b"If that account" in body
    assert [mail["to"] for mail in sent] == ["sam@example.com"]
    link = next(line for line in sent[0]["text"].splitlines() if "#reset=" in line)
    assert link.startswith("https://antsible.example.com/login.html#reset=")
    token = link.split("#reset=")[1]
    assert token not in (Path(auth.accounts._file).read_text())
    status, _, _ = request(f"{address}/api/password/reset", {"token": token, "password": GOOD})
    assert status == 200
    status, body, _ = request(f"{address}/api/password/reset", {"token": token, "password": GOOD})
    assert status == 422 and b"expired or was already used" in body
    sign_in(address, "sam", GOOD)


def test_reset_links_expire(auth: AuthService, monkeypatch: pytest.MonkeyPatch) -> None:
    token = auth.accounts.start_reset("sam")
    now = local_module.time.time()
    monkeypatch.setattr(local_module.time, "time", lambda: now + local_module.RESET_SECONDS + 1)
    with pytest.raises(AccountProblem, match="expired"):
        auth.accounts.finish_reset(token, GOOD)


def test_only_admins_manage_accounts(address: str, auth: AuthService) -> None:
    auth.accounts.set_password("sam", GOOD, must_change=False)
    viewer = sign_in(address, "sam", GOOD)
    admin  = sign_in(address, "root", GOOD)
    assert request(f"{address}/api/accounts", Cookie=viewer)[0] == 401
    status, body, _ = request(f"{address}/api/accounts", Cookie=admin)
    listed = json.loads(body)["accounts"]
    assert status == 200 and {item["username"] for item in listed} == {"root", "sam"}
    assert all("password" not in item for item in listed)
    assert request(f"{address}/api/accounts/temporary", {"username": "root"},
                   Cookie=viewer)[0] == 422
    status, body, _ = request(f"{address}/api/accounts/save",
                              {"username": "pat", "name": "Pat", "email": "pat@example.com"},
                              Cookie=admin)
    assert status == 200
    status, body, _ = request(f"{address}/api/accounts/delete", {"username": "sam"}, Cookie=admin)
    assert status == 200
    assert request(f"{address}/api/runs", Cookie=viewer)[0] == 401


def test_email_settings_must_be_safe(auth: AuthService) -> None:
    with pytest.raises(InvalidSettings, match="only allowed to a server on this machine"):
        auth.change_settings({"smtp": {"security": "none"}}, ROOT)
    with pytest.raises(InvalidSettings, match="never sent unencrypted"):
        auth.change_settings({"smtp": {"host": "localhost", "security": "none",
                                       "username": "a"}}, ROOT)


def test_email_is_sent_over_starttls(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[Any] = []

    class FakeSmtp:
        def __init__(self, host: str, port: int, timeout: float) -> None:
            calls.append(("connect", host, port))
        def __enter__(self) -> "FakeSmtp":
            return self
        def __exit__(self, *_: Any) -> None:
            calls.append(("quit",))
        def starttls(self, context: Any) -> None:
            calls.append(("starttls",))
        def login(self, username: str, _password: str) -> None:
            calls.append(("login", username))
        def send_message(self, message: Any) -> None:
            calls.append(("send", message["To"], message["Subject"]))

    monkeypatch.setattr(mail_module.smtplib, "SMTP", FakeSmtp)
    settings = {"enabled": True, "host": "smtp.example.com", "port": 587, "security": "starttls",
                "username": "bot", "password": "x", "sender": "a@example.com"}
    mail_module.send(settings, "b@example.com", "Hi", "Body")
    assert [call[0] for call in calls] == ["connect", "starttls", "login", "send", "quit"]
    with pytest.raises(MethodUnavailable):
        mail_module.send({**settings, "enabled": False}, "b@example.com", "Hi", "Body")


def test_admins_see_who_is_signed_in_and_can_sign_them_out(address: str) -> None:
    root = sign_in(address, "root", GOOD)
    status, body, _ = request(f"{address}/api/accounts", Cookie=root)
    assert status == 200
    found = json.loads(body)["signed_in"]
    assert [(item["method"], item["username"], item["browsers"]) for item in found] \
        == [("local", "root", 1)]
    assert "token" not in json.dumps(found)
    other = sign_in(address, "root", GOOD)
    status, body, _ = request(f"{address}/api/accounts/sign-out",
                              {"method": "local", "username": "root"}, Cookie=other)
    assert status == 200 and json.loads(body)["signed_out"] == 2
    assert request(f"{address}/api/accounts", Cookie=other)[0] == 401


def test_an_older_sign_in_may_still_change_accounts_and_settings(
        address: str, auth: AuthService, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = sign_in(address, "root", GOOD)
    monkeypatch.setattr(auth, "signed_in_for", lambda _token: 3600.0)
    for path, body in (("/api/accounts/save", {"username": "pat", "name": "Pat", "email": ""}),
                       ("/api/settings", {})):
        status, said, _ = request(f"{address}{path}", body, Cookie=admin)
        assert status == 200, (path, said)


def test_a_new_account_gets_its_password_and_admin_rights_in_one_save(
        address: str, auth: AuthService) -> None:
    admin = sign_in(address, "root", GOOD)
    status, body, _ = request(f"{address}/api/accounts/save",
                              {"username": "pat", "name": "Pat", "email": "",
                               "password": "short"}, Cookie=admin)
    assert status == 422 and auth.accounts.get("pat") is None
    status, body, _ = request(f"{address}/api/accounts/save",
                              {"username": "pat", "name": "Pat", "email": "", "password": GOOD,
                               "must_change": False, "admin": True}, Cookie=admin)
    shown = json.loads(body)["account"]
    assert status == 200 and shown["has_password"] and shown["admin"] and shown["admin_rule"]
    assert "local:pat" in auth.settings["access"]["admins"]
    pat = sign_in(address, "pat", GOOD)
    assert request(f"{address}/api/accounts", Cookie=pat)[0] == 200
    status, _, _ = request(f"{address}/api/accounts/save",
                           {"username": "pat", "name": "Pat", "email": "", "admin": False},
                           Cookie=admin)
    assert status == 200 and "local:pat" not in auth.settings["access"]["admins"]
    assert request(f"{address}/api/accounts", Cookie=pat)[0] == 401


def test_nobody_takes_away_their_own_admin_rights(address: str, auth: AuthService) -> None:
    admin = sign_in(address, "root", GOOD)
    status, body, _ = request(f"{address}/api/accounts/save",
                              {"username": "root", "name": "Root", "email": "root@example.com",
                               "admin": False}, Cookie=admin)
    assert status == 422 and "Another administrator" in json.loads(body)["error"]
    assert "local:root" in auth.settings["access"]["admins"]


def test_a_setup_code_makes_the_first_administrator_and_signs_it_in(tmp_path: Path) -> None:
    fresh  = AuthService(tmp_path / "fresh", state_dir=tmp_path / "fresh-state")
    server = AntsibleServer(("127.0.0.1", 0), RunStore(tmp_path), fresh,
                            org_routes(tmp_path, fresh))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{server.server_port}"
    try:
        assert request(f"{address}/api/setup/admin", {"username": "admin", "password": GOOD})[0] \
            == 401
        status, _, headers = request(f"{address}/api/setup", {"code": fresh._setup_code})
        setup = headers["Set-Cookie"].split(";")[0]
        status, _, _ = request(f"{address}/api/setup/admin",
                               {"username": "admin", "name": "Admin", "password": "weak"},
                               Cookie=setup)
        assert status == 422 and fresh.accounts.get("admin") is None
        status, _, headers = request(f"{address}/api/setup/admin",
                                     {"username": "Admin", "name": "Admin", "password": GOOD},
                                     Cookie=setup)
        assert status == 200
        admin = headers["Set-Cookie"].split(";")[0]
        assert fresh.settings["local"]["enabled"]
        assert fresh.local_admin("admin") == (True, True)
        # Accounts the administrator makes later may sign in too.
        assert "local:*" in fresh.settings["access"]["allow"]
        fresh.accounts.save("pat", "Pat", "", False)
        assert fresh.may_sign_in(Identity("local", "pat"))
        assert request(f"{address}/api/accounts", Cookie=admin)[0] == 200
        # The setup code's session ends once it has done its work.
        assert request(f"{address}/api/accounts", Cookie=setup)[0] == 401
        sign_in(address, "admin", GOOD)
    finally:
        server.shutdown()
        server.server_close()


def test_a_fresh_install_says_the_setup_code_is_the_way_in(tmp_path: Path) -> None:
    fresh = AuthService(tmp_path / "first")
    assert fresh.first_run()
    fresh.accounts.save("someone", "Someone", "", False)
    assert not fresh.first_run()


def test_accounts_are_parsed_once_and_changes_are_seen_at_once(tmp_path: Path,
                                                               monkeypatch: pytest.MonkeyPatch,
                                                               ) -> None:
    accounts = local_module.LocalAccounts(tmp_path)
    accounts.save("kim", "Kim", "", False)
    parsed = []
    real   = json.loads
    monkeypatch.setattr(local_module.json, "loads", lambda text: (parsed.append(1), real(text))[1])
    accounts._cached = None
    for _ in range(5):
        assert accounts.get("kim") is not None
    assert len(parsed) == 1
    # A change written by anything else (a replaced file) is seen at once.
    path = tmp_path / local_module.FOLDER / local_module.FILE_NAME
    data = real(path.read_text())
    data["kim"]["disabled"] = True
    other = path.with_suffix(".other")
    other.write_text(json.dumps(data))
    other.replace(path)
    found = accounts.get("kim")
    assert found is not None and found.disabled
    # A change through the class never leaves a stale copy, even in the same time tick.
    accounts.save("kim", "Kim", "", False)
    found = accounts.get("kim")
    assert found is not None and not found.disabled


def test_deleting_an_account_removes_its_administrator_rule(tmp_path: Path) -> None:
    from antsible.auth.identity import Identity
    from antsible.auth.service  import AuthService
    auth = AuthService(tmp_path / "config", state_dir=tmp_path / "state")
    setup = Identity("setup", "setup")
    auth.change_settings({"local": {"enabled": True}, "access": {"admins": ["local:root"]}}, setup)
    auth.accounts.save("pat", "Pat", "", False)
    auth.set_local_admin("pat", True, setup)
    assert "local:pat" in auth.settings["access"]["admins"]
    auth.set_local_admin("pat", False, setup)
    auth.accounts.delete("pat")
    assert "local:pat" not in auth.settings["access"]["admins"]
