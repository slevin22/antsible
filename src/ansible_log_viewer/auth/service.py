"""Ties settings, sessions, rules, and sign-in methods together."""

# =============================================================================
# Imports
# =============================================================================

import logging
import secrets
import threading

from pathlib import Path
from typing  import Any

from ansible_log_viewer.auth          import ldap_login, oidc, pam
from ansible_log_viewer.auth.identity import (
    METHODS,
    SETUP_METHOD,
    Identity,
    MethodUnavailable,
    SignInFailed,
    any_rule_matches,
)
from ansible_log_viewer.auth.sessions import AttemptLimiter, SessionStore
from ansible_log_viewer.auth.settings import (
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
CODE_BYTES    = 18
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

    def __init__(self, folder: Path, loopback_only: bool) -> None:
        self._file          = SettingsFile(folder)
        self._loopback_only = loopback_only
        self._lock          = threading.Lock()
        self._sessions      = SessionStore()
        self._limiter       = AttemptLimiter()
        self.oidc           = oidc.OidcFlow()
        self.settings       = self._file.load()
        validate(self.settings, loopback_only)
        self._setup_code    = ""
        self._new_setup_code()

    # -- who and what ---------------------------------------------------------

    def is_admin(self, identity: Identity | None) -> bool:
        """Return whether someone may change settings."""
        if identity is None:
            return False
        if identity.method == SETUP_METHOD:
            return True
        return self._method_on(identity) and any_rule_matches(
            self.settings["access"]["admins"], identity)

    def may_view(self, identity: Identity | None) -> bool:
        """Return whether someone may read runs. Rules apply afresh to every request."""
        if not self.settings["access"]["require_sign_in"]:
            return True
        if identity is None:
            return False
        if self.is_admin(identity):
            return True
        return self._method_on(identity) and any_rule_matches(
            self.settings["access"]["allow"], identity)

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
        if method not in PASSWORDS or method not in self.enabled_methods():
            raise SignInFailed("method not enabled")

        keys = (f"client {client}", f"account {method}:{username.lower()}")
        if not self._limiter.begin(*keys):
            LOGGER.warning("Sign-in paused after too many attempts from %s", client)
            raise TooManyAttempts
        try:
            identity = PASSWORDS[method](self.settings[method], username, password)
        except SignInFailed as error:
            self.note_failure(method, client, error)
            raise
        self._limiter.succeeded(*keys)
        return self.start_session(identity, client)

    def start_session(self, identity: Identity, client: str) -> str:
        """Return a session token for someone who has proved who they are."""
        if not (self.is_admin(identity) or (self._method_on(identity) and any_rule_matches(
                self.settings["access"]["allow"], identity))):
            LOGGER.warning("Sign-in refused by the access rules: %s:%r from %s",
                           identity.method, identity.username, client)
            raise SignInFailed("not allowed by the access rules")
        LOGGER.info("Signed in: %s:%r from %s", identity.method, identity.username, client)
        hours = self.settings["access"]["session_hours"]
        return self._sessions.create(identity, hours * 3600)

    def use_setup_code(self, code: str, client: str) -> str:
        """Exchange the setup code for a short admin session. Each code works once."""
        key = f"setup {client}"
        if not self._limiter.begin(key):
            raise TooManyAttempts
        with self._lock:
            if not secrets.compare_digest(code.encode(), self._setup_code.encode()):
                LOGGER.warning("Wrong setup code from %s", client)
                raise SignInFailed("wrong setup code")
            self._new_setup_code()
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

    def _new_setup_code(self) -> None:
        self._setup_code = secrets.token_urlsafe(CODE_BYTES)
        LOGGER.info("Setup code for the settings page: %s", self._setup_code)

    # -- settings -------------------------------------------------------------

    def change_settings(self, update: Any, who: Identity) -> bool:
        """Validate and store changed settings; return whether a restart is needed."""
        with self._lock:
            changed: Settings = merged(self.settings, update)
            validate(changed, self._loopback_only)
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
