"""Ties settings, sessions, rules, and sign-in methods together."""

# =============================================================================
# Imports
# =============================================================================

import json
import logging
import os
import secrets
import threading
import time

from dataclasses import replace
from pathlib     import Path
from typing      import Any

from antsible.auth          import ldap_login, mail, oidc, pam
from antsible.auth.local    import (METHOD, AccountProblem, LocalAccounts,
                                    password_problem, temporary_password)
from antsible.auth.identity import (
                                    METHODS,
                                    SETUP_METHOD,
                                    Identity,
                                    MethodUnavailable,
                                    SignInFailed,
                                    any_rule_matches,
                                    )
from antsible.auth.sessions import AttemptLimiter, SessionStore
from antsible.auth.settings import (
                                    NEEDS_RESTART,
                                    Settings,
                                    SettingsFile,
                                    merged,
                                    validate,
                                    )


# =============================================================================
# Constants
# =============================================================================

LOGGER        = logging.getLogger(__name__)
SETUP_SECONDS = 3600
PRODUCT       = "Antsible"
CODE_BYTES    = 18
# A setup code asked for with ``antsible-server setup-code``: in this file of the state folder,
# for this long, once.
CODE_FILE     = "setup-code"
CODE_MINUTES  = 15
PASSWORDS     = {"pam": pam.authenticate, "ldap": ldap_login.authenticate}
TESTS         = {"ldap": ldap_login.test, "oidc": oidc.test}


# =============================================================================
# Types
# =============================================================================

class TooManyAttempts(Exception):
    """Sign-in is paused for this client or account."""


# =============================================================================
# Core Logic
# =============================================================================

class AuthService:
    """Decides who may do what. Safe to use from several threads."""

    def __init__(self, folder: Path, state_dir: Path | None = None) -> None:
        self._file          = SettingsFile(folder)
        # Local accounts live with the server's state, never in its settings or config.
        self.accounts       = LocalAccounts(state_dir or folder)
        self._tokens: Any   = None
        self._passwords     = {**PASSWORDS, METHOD: self.accounts.authenticate}
        self._lock          = threading.Lock()
        self._sessions      = SessionStore()
        self._limiter       = AttemptLimiter()
        self.oidc           = oidc.OidcFlow()
        self.settings       = self._file.load()
        validate(self.settings)
        self._state_dir     = state_dir or folder
        # Made only while no administrator exists (a first run, or every administrator gone):
        # otherwise the way in is ``antsible-server setup-code``, run on the server itself.
        self._setup_code    = ""
        if not self.has_admin():
            self._new_setup_code()

    # -- who and what ---------------------------------------------------------

    def is_admin(self, identity: Identity | None) -> bool:
        """Return whether someone may change settings. Never through an API token."""
        if identity is None or identity.scope is not None:
            return False
        if identity.method == SETUP_METHOD:
            return True
        if self.needs_new_password(identity):
            return False
        return self._method_on(identity) and any_rule_matches(
            self.settings["access"]["admins"], identity)

    def may_view(self, identity: Identity | None) -> bool:
        """Return whether someone may read runs. Rules apply afresh to every request."""
        if self.needs_new_password(identity):
            return False
        if not self.settings["access"]["require_sign_in"]:
            return True
        if identity is None:
            return False
        # A token's person may view as they themselves may (an administrator's token too).
        if self.is_admin(replace(identity, scope=None)):
            return True
        return self._method_on(identity) and any_rule_matches(
            self.settings["access"]["allow"], identity)

    def session_valid(self, identity: Identity | None) -> bool:
        """Whether a signed-in person may still act at all: under the rules as they are now
        (a method switched off, or a rule removed, takes effect at once), and not while a
        temporary password waits to be changed. Signed out is a matter for each route."""
        if identity is None or identity.method == SETUP_METHOD:
            return True
        if self.needs_new_password(identity):
            return False
        return self.is_admin(replace(identity, scope=None)) or (
            self._method_on(identity) and any_rule_matches(self.settings["access"]["allow"],
                                                           identity))

    def needs_new_password(self, identity: Identity | None) -> bool:
        """Whether someone signed in with a temporary password that must be changed first.
        Until it is, they may do nothing else."""
        return identity is not None and identity.method == METHOD \
            and self.accounts.must_change(identity.username)

    def has_admin(self) -> bool:
        """Whether someone can sign in as an administrator: a rule naming a local account that
        exists, or any rule of another sign-in method that is switched on."""
        enabled = self.enabled_methods()
        for rule in self.settings["access"]["admins"]:
            method, _, name = rule.partition(":")
            if method not in enabled:
                continue
            if method != METHOD:
                return True
            if (name == "*" and self.accounts.accounts()) or self.accounts.get(name):
                return True
        return False

    def setup_code_active(self) -> bool:
        """Whether a setup code works now, so the sign-in page offers its field."""
        return bool(self._setup_code and not self.has_admin()) or bool(self._asked_code())

    def _asked_code(self) -> str:
        """The code ``antsible-server setup-code`` wrote, while it lasts; else nothing."""
        try:
            found = json.loads((self._state_dir / CODE_FILE).read_text())
        except (OSError, ValueError):
            return ""
        if not isinstance(found, dict) or not isinstance(found.get("code"), str) \
                or not isinstance(found.get("expires"), (int, float)) \
                or found["expires"] < time.time():
            return ""
        return found["code"]

    def first_run(self) -> bool:
        """Whether nobody can sign in yet: local accounts are the only method and none exists,
        so the setup code is the way in."""
        return self.enabled_methods() == [METHOD] and not self.accounts.accounts()

    def enabled_methods(self) -> list[str]:
        """Return the sign-in methods that are switched on."""
        return [method for method in METHODS if self.settings[method]["enabled"]]

    def identify(self, token: str | None) -> Identity | None:
        """Return who a session token belongs to."""
        return self._sessions.find(token) if token else None

    def signed_in_for(self, token: str | None) -> float | None:
        """Seconds since this session signed in, or ``None`` without a live session."""
        return self._sessions.age(token) if token else None

    def _method_on(self, identity: Identity) -> bool:
        return identity.method in self.enabled_methods()

    # -- signing in and out ---------------------------------------------------

    def sign_in(self, method: str, username: str, password: str, client: str) -> str:
        """Check a password and return a session token."""
        if method not in self._passwords or method not in self.enabled_methods():
            raise SignInFailed("method not enabled")

        keys = (f"client {client}", f"account {method}:{username.strip().lower()}")
        if not self._limiter.begin(*keys):
            LOGGER.warning("Sign-in paused after too many attempts from %s", client)
            raise TooManyAttempts
        try:
            identity = self._passwords[method](self.settings[method], username, password)
        except SignInFailed as error:
            self.note_failure(method, client, error)
            raise
        self._limiter.succeeded(*keys)
        return self.start_session(identity, client)

    def start_session(self, identity: Identity, client: str) -> str:
        """Return a session token for someone who has proved who they are."""
        # The admin rule is read directly: an administrator with a temporary password must be
        # able to sign in to choose a new one.
        admin = self._method_on(identity) and any_rule_matches(
            self.settings["access"]["admins"], identity)
        if not (admin or (self._method_on(identity) and any_rule_matches(
                self.settings["access"]["allow"], identity))):
            LOGGER.warning("Sign-in refused by the access rules: %s:%r from %s",
                           identity.method, identity.username, client)
            raise SignInFailed("not allowed by the access rules")
        LOGGER.info("Signed in: %s:%r from %s", identity.method, identity.username, client)
        hours = self.settings["access"]["session_hours"]
        idle  = self.settings["access"].get("idle_minutes", 0)
        return self._sessions.create(identity, hours * 3600, idle * 60)

    def use_setup_code(self, code: str, client: str) -> str:
        """Exchange the setup code for a short admin session. Each code works once."""
        key = f"setup {client}"
        if not self._limiter.begin(key):
            raise TooManyAttempts
        with self._lock:
            # The first-run code only while no administrator exists; a code asked for on the
            # server until it expires. Each works once.
            first = self._setup_code if not self.has_admin() else ""
            asked = self._asked_code()
            if first and secrets.compare_digest(code.encode(), first.encode()):
                self._setup_code = ""
            elif asked and secrets.compare_digest(code.encode(), asked.encode()):
                (self._state_dir / CODE_FILE).unlink(missing_ok=True)
            else:
                LOGGER.warning("Wrong setup code from %s", client)
                raise SignInFailed("wrong setup code")
        self._limiter.succeeded(key)
        LOGGER.info("Setup code used from %s", client)
        return self._sessions.create(Identity(SETUP_METHOD, "setup"), SETUP_SECONDS)

    @staticmethod
    def note_failure(method: str, client: str, error: Exception) -> None:
        """Log why a sign-in failed. The visitor is told only that it did."""
        LOGGER.warning("Sign-in failed: %s from %s: %s", method, client, error)

    def sign_out(self, token: str | None) -> None:
        """End a session."""
        if token:
            self._sessions.end(token)

    # -- local accounts -------------------------------------------------------

    def connect_tokens(self, store: Any) -> None:
        """Keep a token store in step with accounts: a token works only while its person may
        sign in, and goes when they are signed out everywhere or their password is reset."""
        self._tokens    = store
        store.holder_ok = self.may_hold_token

    def may_hold_token(self, identity: Identity) -> bool:
        """Whether a token's person (without groups) may still use it: their sign-in method
        is on, the access rules let them in, and a local account is there and switched on."""
        if identity.method == METHOD:
            account = self.accounts.get(identity.username)
            if account is None or account.disabled:
                return False
        return self._method_on(identity) and any_rule_matches(
            [*self.settings["access"]["allow"], *self.settings["access"]["admins"]], identity)

    def _end_tokens(self, identity: Identity) -> None:
        if self._tokens is not None:
            gone = self._tokens.revoke_of(identity)
            if gone:
                LOGGER.info("Removed %d API tokens of %s:%r", len(gone), identity.method,
                            identity.username)

    def end_sessions_of(self, identity: Identity) -> int:
        """Sign someone out everywhere, and remove their API tokens. Returns how many browsers
        were signed out."""
        self._end_tokens(identity)
        return self._sessions.end_for(identity)

    def signed_in(self) -> list[dict[str, Any]]:
        """Who is signed in now, each person once, without tokens."""
        return self._sessions.signed_in()

    def change_own_password(self, identity: Identity, token: str | None, current: str,
                            new: str) -> None:
        """A local account changes its own password; its other sessions end."""
        if identity.method != METHOD:
            raise AccountProblem("Only local accounts have a password here.")
        key = f"change {identity.username}"
        if not self._limiter.begin(key):
            raise TooManyAttempts
        self.accounts.change_own(identity.username, current, new)
        self._limiter.succeeded(key)
        self._sessions.end_for(identity, keep=token)
        LOGGER.info("Password changed by local:%r", identity.username)

    def set_temporary_password(self, username: str, who: Identity) -> str:
        """An administrator gives an account a temporary password, to be changed at the next
        sign-in. Its sessions end. Returns the password, to be passed on once."""
        password = temporary_password()
        self.accounts.set_password(username, password, must_change=True)
        self._sessions.end_for(Identity(METHOD, username))
        self._end_tokens(Identity(METHOD, username))
        LOGGER.info("Temporary password set for local:%r by %s:%r", username, who.method,
                    who.username)
        return password

    def set_password_for(self, username: str, password: str, must_change: bool,
                         who: Identity) -> None:
        """An administrator sets an account's password, as typed in the Accounts tab. The
        account's other browsers and tokens end, unless it is the administrator's own."""
        self.accounts.set_password(username, password, must_change)
        if who != Identity(METHOD, username):
            self._sessions.end_for(Identity(METHOD, username))
            self._end_tokens(Identity(METHOD, username))
        LOGGER.info("Password set for local:%r by %s:%r", username, who.method, who.username)

    def local_admin(self, username: str) -> tuple[bool, bool]:
        """Whether a local account is an administrator, and whether through its own rule
        (``local:<username>``), the one the Accounts tab switches on and off."""
        admins = self.settings["access"]["admins"]
        return (any_rule_matches(admins, Identity(METHOD, username)),
                f"{METHOD}:{username}" in admins)

    def may_sign_in(self, identity: Identity) -> bool:
        """Whether the access rules let someone sign in: their method is on and a rule in Who
        may view, or in the administrators', names them."""
        return self._method_on(identity) and any_rule_matches(
            [*self.settings["access"]["allow"], *self.settings["access"]["admins"]], identity)

    def set_local_admin(self, username: str, admin: bool, who: Identity) -> None:
        """Add or remove a local account's own administrator rule. Nobody removes their own,
        so the last administrator cannot shut everyone out by a slip; another does it."""
        rule   = f"{METHOD}:{username}"
        admins = list(self.settings["access"]["admins"])
        if admin == (rule in admins):
            return
        if not admin and who == Identity(METHOD, username):
            raise AccountProblem("Another administrator must take away your own "
                                 "administrator rights.")
        admins = [*admins, rule] if admin else [kept for kept in admins if kept != rule]
        self.change_settings({"access": {"admins": admins}}, who)

    def make_first_admin(self, username: str, name: str, password: str, who: Identity,
                         client: str) -> str:
        """From a setup-code session: switch local accounts on and let local accounts sign in,
        give the account this password (making it if needed), make it an administrator, and
        sign it in. Returns its session
        token. An existing account keeps its email, so a forgotten admin password can be
        replaced the same way."""
        if who.method != SETUP_METHOD:
            raise AccountProblem("Only a setup code makes the first administrator.")
        problem = password_problem(password, username)
        if problem:
            raise AccountProblem(problem)
        existing = self.accounts.get(username)
        self.accounts.save(username, name, existing.email if existing else "", False)
        self.accounts.set_password(username, password, must_change=False)
        rule   = f"{METHOD}:{username}"
        admins = self.settings["access"]["admins"]
        # Local accounts are made only by administrators, so having one means being let in:
        # without local:* in Who may sign in and view, every account but an administrator's is
        # refused.
        allow = self.settings["access"]["allow"]
        if not any(entry.startswith(f"{METHOD}:") for entry in allow):
            allow = [*allow, f"{METHOD}:*"]
        self.change_settings({"local" : {"enabled": True},
                              "access": {"admins": admins if rule in admins else [*admins, rule],
                                         "allow" : allow}}, who)
        LOGGER.info("First administrator local:%r made with a setup code from %s", username,
                    client)
        return self.start_session(Identity(METHOD, username), client)

    def reset_address(self, token: str) -> str:
        """The link a reset email carries. The token is in the fragment, so it never reaches
        a server log or another site."""
        public = self.settings["https"]["public_url"].rstrip("/")
        if not public:
            raise MethodUnavailable("Set the public address under Settings, HTTPS, so emailed "
                                    "links point at this server.")
        return f"{public}/login.html#reset={token}"

    def email_reset(self, username: str) -> None:
        """Email an account a single-use link to choose a new password."""
        account = self.accounts.get(username)
        if account is None or not account.email or account.disabled:
            raise AccountProblem("This account has no email address to send a link to.")
        if not mail.is_ready(self.settings["smtp"]):
            raise MethodUnavailable("Email is not set up; see Settings, Email.")
        link = self.reset_address(self.accounts.start_reset(username))
        name = PRODUCT
        mail.send(self.settings["smtp"], account.email, f"Choose a password for {name}",
                  f"Hello {account.name or username},\n\n"
                  f"Use this link to choose a password for your {name} account "
                  f"({username}):\n\n{link}\n\nIt works once, for 30 minutes. If you did not "
                  f"expect this, you can ignore it.\n")
        LOGGER.info("Reset link emailed to local:%r", username)

    def forgot_password(self, username: str, client: str) -> None:
        """Email a reset link if the account exists and has an address. Says nothing either
        way, so nobody can find out which accounts exist."""
        name = username.strip().lower()
        if not self._limiter.begin(f"forgot {client}", f"forgot {name}"):
            raise TooManyAttempts
        if METHOD not in self.enabled_methods():
            return

        # Sent in the background, so the reply takes as long whether or not the account
        # exists: the time an email takes would otherwise tell.
        def send() -> None:
            try:
                self.email_reset(name)
            except (AccountProblem, MethodUnavailable) as error:
                LOGGER.info("No reset link for %r: %s", name, error)
        threading.Thread(target=send, daemon=True, name="reset-email").start()

    def finish_reset(self, token: str, password: str, client: str) -> None:
        """Choose a new password with an emailed link; every session of the account ends."""
        if not self._limiter.begin(f"reset {client}"):
            raise TooManyAttempts
        username = self.accounts.finish_reset(token, password)
        self._sessions.end_for(Identity(METHOD, username))
        self._end_tokens(Identity(METHOD, username))
        LOGGER.info("Password chosen with a reset link for local:%r", username)

    def _new_setup_code(self) -> None:
        # Logged only on a first run, when nothing else can let anyone in; codes asked for
        # later go only to whoever asked, on the server (write_setup_code).
        self._setup_code = secrets.token_urlsafe(CODE_BYTES)
        LOGGER.info("Setup code for the settings page: %s", self._setup_code)

    # -- settings -------------------------------------------------------------

    def change_settings(self, update: Any, who: Identity) -> bool:
        """Validate and store changed settings; return whether a restart is needed."""
        with self._lock:
            changed: Settings = merged(self.settings, update)
            validate(changed)
            self._file.save(changed)
            restart       = any(changed["https"][name] != self.settings["https"][name]
                                for name in NEEDS_RESTART)
            self.settings = changed
        LOGGER.info("Settings changed by %s:%r", who.method, who.username)
        return restart

    def test_method(self, method: str) -> str:
        """Try a method's stored settings and describe the outcome."""
        if method not in TESTS:
            raise MethodUnavailable("There is no connection to test for this method.")
        return TESTS[method](self.settings[method])


def write_setup_code(state_dir: Path) -> tuple[str, float]:
    """A new setup code, valid for CODE_MINUTES and once, written where the server reads it
    (readable only by the state folder's owner, the service's user). Returns it and when it
    expires. Run on the server by root or the service user."""
    code    = secrets.token_urlsafe(CODE_BYTES)
    expires = time.time() + CODE_MINUTES * 60
    path    = state_dir / CODE_FILE
    temporary = path.with_name(f".{CODE_FILE}.{secrets.token_hex(4)}")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "w") as sink:
        json.dump({"code": code, "expires": expires}, sink)
    if os.geteuid() == 0:
        owner = state_dir.stat()
        os.chown(temporary, owner.st_uid, owner.st_gid)
    os.replace(temporary, path)
    return code, expires
