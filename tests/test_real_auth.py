"""Sign-in against a real PAM stack, a real LDAP server, and a real OIDC provider."""

# =============================================================================
# Imports
# =============================================================================

import os
import shutil
import ssl
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from collections.abc import Iterator
from http.cookiejar  import CookieJar
from pathlib         import Path
from typing          import Any

import pytest

from conftest import org_routes

from ansible_log_viewer.auth           import ldap_login, oidc, pam
from ansible_log_viewer.auth.identity  import Identity, MethodUnavailable, SignInFailed
from ansible_log_viewer.auth.service   import AuthService
from ansible_log_viewer.auth.settings  import defaults, tls_context
from ansible_log_viewer.runs           import RunStore
from ansible_log_viewer.server         import ViewerServer


# =============================================================================
# Constants
# =============================================================================

PASSWORD  = "Fixture pass word 1"
LDAP_PORT = 3636
DEX       = "http://127.0.0.1:5556/dex"
SETUP     = Identity("setup", "setup")

SLAPD = """
include /etc/ldap/schema/core.schema
include /etc/ldap/schema/cosine.schema
include /etc/ldap/schema/inetorgperson.schema
modulepath /usr/lib/ldap
moduleload back_mdb
TLSCertificateFile    {work}/cert.pem
TLSCertificateKeyFile {work}/key.pem
database mdb
suffix "dc=example,dc=test"
rootdn "cn=search,dc=example,dc=test"
rootpw search-password
directory {work}/data
"""

ENTRIES = f"""
dn: dc=example,dc=test
objectClass: dcObject
objectClass: organization
dc: example
o: example

dn: ou=people,dc=example,dc=test
objectClass: organizationalUnit
ou: people

dn: ou=groups,dc=example,dc=test
objectClass: organizationalUnit
ou: groups

dn: ou=other,ou=groups,dc=example,dc=test
objectClass: organizationalUnit
ou: other

dn: uid=olga,ou=people,dc=example,dc=test
objectClass: inetOrgPerson
uid: olga
cn: Olga
sn: O
userPassword: {PASSWORD}

dn: cn=ops,ou=groups,dc=example,dc=test
objectClass: groupOfNames
cn: ops
member: uid=olga,ou=people,dc=example,dc=test

dn: cn=admins,ou=other,ou=groups,dc=example,dc=test
objectClass: groupOfNames
cn: admins
description: Unique Admins
member: uid=olga,ou=people,dc=example,dc=test
"""


# =============================================================================
# Helpers
# =============================================================================

def need(*programs: str) -> None:
    for program in programs:
        if shutil.which(program, path=os.environ["PATH"] + ":/usr/sbin") is None:
            pytest.skip(f"{program} is not installed")


def run(*command: str, **options: Any) -> None:
    subprocess.run(command, check=True, capture_output=True, text=True, **options)


def wait_for(check: Any) -> None:
    deadline = time.monotonic() + 15
    while True:
        try:
            check()
            return
        except Exception:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.2)


# =============================================================================
# Tests: PAM
# =============================================================================

@pytest.fixture(scope="module")
def account() -> str:
    need("useradd", "chpasswd")
    if os.geteuid() != 0:
        pytest.skip("creating a test account needs root")
    run("useradd", "-m", "olga")
    run("groupadd", "ops")
    run("usermod", "-aG", "ops", "olga")
    run("chpasswd", input=f"olga:{PASSWORD}\n")
    return "olga"


def test_pam_accepts_the_right_password_and_reports_groups(account: str) -> None:
    identity = pam.authenticate({"service": "login"}, account, PASSWORD)
    assert (identity.method, identity.username) == ("pam", "olga")
    assert "ops" in identity.groups


@pytest.mark.parametrize("password", ["wrong", "", "\0", PASSWORD + "\0x"])
def test_pam_refuses_wrong_passwords(account: str, password: str) -> None:
    with pytest.raises(SignInFailed):
        pam.authenticate({"service": "login"}, account, password)


def test_pam_refuses_expired_accounts(account: str) -> None:
    run("usermod", "--expiredate", "1", account)
    try:
        with pytest.raises(SignInFailed):
            pam.authenticate({"service": "login"}, account, PASSWORD)
    finally:
        run("usermod", "--expiredate", "", account)


# =============================================================================
# Tests: LDAP
# =============================================================================

@pytest.fixture(scope="module")
def directory(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Any]]:
    need("slapd", "openssl", "slapadd")
    pytest.importorskip("ldap")
    work = tmp_path_factory.mktemp("ldap")
    (work / "data").mkdir()
    run("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2",
        "-keyout", str(work / "key.pem"), "-out", str(work / "cert.pem"),
        "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1")
    (work / "slapd.conf").write_text(SLAPD.format(work=work))
    (work / "entries.ldif").write_text(ENTRIES.lstrip())
    run("/usr/sbin/slapadd", "-f", str(work / "slapd.conf"), "-l", str(work / "entries.ldif"))

    url     = f"ldaps://127.0.0.1:{LDAP_PORT}"
    process = subprocess.Popen(["/usr/sbin/slapd", "-d", "0", "-f", str(work / "slapd.conf"),
                                "-h", f"{url} ldap://127.0.0.1:3389"])
    settings = {
        **defaults()["ldap"],
        "enabled"      : True,
        "url"          : url,
        "ca_file"      : str(work / "cert.pem"),
        "bind_dn"      : "cn=search,dc=example,dc=test",
        "bind_password": "search-password",
        "user_base"    : "ou=people,dc=example,dc=test",
        "group_base"   : "ou=groups,dc=example,dc=test",
        "group_filter" : "(member={dn})",
    }
    try:
        wait_for(lambda: ldap_login.test(settings))
        yield settings
    finally:
        process.terminate()
        process.wait(timeout=10)


def test_ldap_accepts_the_right_password_and_reports_groups(directory: dict[str, Any]) -> None:
    identity = ldap_login.authenticate(directory, "olga", PASSWORD)
    assert (identity.method, identity.username) == ("ldap", "olga")
    assert {"ops", "cn=ops,ou=groups,dc=example,dc=test"} <= identity.groups


def test_ldap_short_group_names_only_count_directly_under_the_base(
    directory: dict[str, Any],
) -> None:
    groups = ldap_login.authenticate(directory, "olga", PASSWORD).groups
    assert "cn=admins,ou=other,ou=groups,dc=example,dc=test" in groups
    assert "admins" not in groups


def test_ldap_unique_group_names_count_anywhere_under_the_base(directory: dict[str, Any]) -> None:
    named  = {**directory, "group_name_attribute": "description"}
    groups = ldap_login.authenticate(named, "olga", PASSWORD).groups
    assert "Unique Admins" in groups
    assert "admins" not in groups


@pytest.mark.parametrize(("username", "password"), [
    ("olga", "wrong"), ("olga", ""), ("", PASSWORD), ("nobody", PASSWORD),
    ("*", PASSWORD), ("olga)(uid=*", PASSWORD), ("ol*", PASSWORD),
])
def test_ldap_refuses_wrong_and_crafted_credentials(
    directory: dict[str, Any], username: str, password: str,
) -> None:
    with pytest.raises(SignInFailed):
        ldap_login.authenticate(directory, username, password)


def test_ldap_refuses_a_server_it_cannot_verify(directory: dict[str, Any]) -> None:
    with pytest.raises(MethodUnavailable):
        ldap_login.authenticate({**directory, "ca_file": ""}, "olga", PASSWORD)


def test_ldap_start_tls_works(directory: dict[str, Any]) -> None:
    upgraded = {**directory, "url": "ldap://127.0.0.1:3389", "start_tls": True}
    assert ldap_login.authenticate(upgraded, "olga", PASSWORD).username == "olga"


# =============================================================================
# Tests: OpenID Connect
# =============================================================================

@pytest.fixture(scope="module")
def viewer(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[str, AuthService]]:
    need("dex")
    pytest.importorskip("jwt")
    work   = tmp_path_factory.mktemp("oidc")
    auth   = AuthService(work / "config", loopback_only=True)
    server = ViewerServer(("127.0.0.1", 0), RunStore(work / "runs"), auth, org_routes(work, auth))
    site   = f"http://127.0.0.1:{server.server_port}"
    threading.Thread(target=server.serve_forever, daemon=True).start()

    (work / "dex.yml").write_text(f"""
issuer: {DEX}
storage: {{type: memory}}
web: {{http: 127.0.0.1:5556}}
oauth2: {{skipApprovalScreen: true}}
connectors: [{{type: mockCallback, id: mock, name: Mock}}]
staticClients:
  - id: antsible
    name: Antsible
    secret: dex-client-secret
    redirectURIs: ['{site}/auth/oidc/callback']
""")
    process = subprocess.Popen(["dex", "serve", str(work / "dex.yml")],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        wait_for(lambda: urllib.request.urlopen(f"{DEX}/.well-known/openid-configuration"))
        auth.change_settings({
            "access": {"require_sign_in": True, "admins": ["oidc:@authors"]},
            "https" : {"public_url": site},
            "oidc"  : {"enabled": True, "issuer": DEX, "client_id": "antsible",
                       "client_secret": "dex-client-secret",
                       "scopes": "openid email groups profile", "username_claim": "email"},
        }, SETUP)
        yield site, auth
    finally:
        process.terminate()
        process.wait(timeout=10)
        server.shutdown()
        server.server_close()


def browser() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))


class StopAtCallback(urllib.request.HTTPRedirectHandler):
    """Follows the provider's redirects but not the last one, and keeps its address."""

    def __init__(self) -> None:
        self.callback = ""

    def redirect_request(self, req: Any, fp: Any, code: Any, msg: Any, headers: Any,
                         newurl: str) -> Any:
        if "/auth/oidc/callback" in newurl:
            self.callback = newurl
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def callback_address(site: str, *handlers: Any) -> str:
    """Sign in at the provider and return the address it sends the browser back to."""
    stop = StopAtCallback()
    with pytest.raises(urllib.error.HTTPError):
        urllib.request.build_opener(stop, *handlers).open(f"{site}/auth/oidc/start", timeout=10)
    assert stop.callback
    return stop.callback


def status(opener: urllib.request.OpenerDirector, url: str) -> int:
    try:
        return opener.open(url, timeout=10).status
    except urllib.error.HTTPError as error:
        return error.code


def test_oidc_signs_in_through_the_whole_flow(viewer: tuple[str, AuthService]) -> None:
    site, _ = viewer
    opener  = browser()
    assert status(opener, f"{site}/api/runs") == 401
    assert opener.open(f"{site}/auth/oidc/start", timeout=10).url == f"{site}/"
    assert status(opener, f"{site}/api/runs") == 200
    assert status(opener, f"{site}/api/settings") == 200


def test_oidc_refuses_an_answer_meant_for_another_browser(viewer: tuple[str, AuthService]) -> None:
    site, _  = viewer
    callback = callback_address(site)
    victim   = browser()
    assert victim.open(callback, timeout=10).url.endswith("problem=failed")
    assert status(victim, f"{site}/api/runs") == 401


def test_oidc_answers_work_once(viewer: tuple[str, AuthService]) -> None:
    site, auth = viewer
    callback   = callback_address(site)
    query      = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(callback).query))
    flow       = auth.oidc
    assert flow.finish(auth.settings, query["state"], query["code"]).username
    with pytest.raises(SignInFailed):
        flow.finish(auth.settings, query["state"], query["code"])


def test_oidc_reports_username_and_groups(viewer: tuple[str, AuthService]) -> None:
    site, auth = viewer
    query      = dict(urllib.parse.parse_qsl(
        urllib.parse.urlsplit(callback_address(site)).query))
    identity   = auth.oidc.finish(auth.settings, query["state"], query["code"])
    assert identity.method == "oidc"
    assert "@" in identity.username
    assert "authors" in identity.groups


def test_oidc_people_no_rule_covers_are_refused(viewer: tuple[str, AuthService]) -> None:
    site, auth = viewer
    auth.change_settings({"access": {"admins": ["oidc:@others"]}}, SETUP)
    try:
        opener = browser()
        assert opener.open(f"{site}/auth/oidc/start", timeout=10).url.endswith("problem=failed")
        assert status(opener, f"{site}/api/runs") == 401
    finally:
        auth.change_settings({"access": {"admins": ["oidc:@authors"]}}, SETUP)


def test_oidc_issuer_must_match_exactly(viewer: tuple[str, AuthService]) -> None:
    _, auth = viewer
    with pytest.raises(MethodUnavailable, match="match exactly"):
        oidc.test({**auth.settings["oidc"], "issuer": DEX + "/"})


# =============================================================================
# Tests: built-in HTTPS
# =============================================================================

def test_built_in_https_serves_pages_and_marks_cookies_secure(tmp_path: Path) -> None:
    need("openssl")
    run("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2",
        "-keyout", str(tmp_path / "key.pem"), "-out", str(tmp_path / "cert.pem"),
        "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1")
    auth = AuthService(tmp_path / "config", loopback_only=False)
    auth.change_settings({"https": {"certificate": str(tmp_path / "cert.pem"),
                                    "key"        : str(tmp_path / "key.pem")}}, SETUP)
    server = ViewerServer(("127.0.0.1", 0), RunStore(tmp_path), auth, org_routes(tmp_path, auth),
                          tls_context(auth.settings))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        context = ssl.create_default_context(cafile=str(tmp_path / "cert.pem"))
        url     = f"https://localhost:{server.server_port}/api/session"
        with urllib.request.urlopen(url, context=context, timeout=5) as response:
            assert b'"secure":true' in response.read()
            assert "max-age" in response.headers["Strict-Transport-Security"]
    finally:
        server.shutdown()
        server.server_close()
