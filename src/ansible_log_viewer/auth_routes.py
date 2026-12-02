"""Web routes for signing in and changing settings."""

# =============================================================================
# Imports
# =============================================================================

import urllib.parse

from dataclasses import dataclass, field
from http        import HTTPStatus
from typing      import Any

from ansible_log_viewer.auth.identity import Identity, MethodUnavailable, SignInFailed
from ansible_log_viewer.auth.service  import AuthService, TooManyAttempts
from ansible_log_viewer.auth.settings import InvalidSettings, schema, without_secrets
from ansible_log_viewer.request_info  import STATE_COOKIE, RequestInfo


# =============================================================================
# Constants
# =============================================================================

PASSWORD_LABELS = {"pam": "System account", "ldap": "Directory account"}
REFUSED         = "Sign-in failed."
NOT_SECURE      = "Signing in needs HTTPS. This page was opened over an unencrypted connection."
PAUSED          = "Too many attempts. Try again in a few minutes."


# =============================================================================
# Types
# =============================================================================

@dataclass
class Reply:
    """An answer for the server to send."""

    body    : Any        = None
    status  : HTTPStatus = HTTPStatus.OK
    cookies : list[str]  = field(default_factory=list)
    location: str | None = None


# =============================================================================
# Helpers
# =============================================================================

def problem(message: str, status: HTTPStatus) -> Reply:
    """Return an error the page can show."""
    return Reply({"error": message}, status)


def text_field(body: dict[str, Any], name: str) -> str:
    """Return a text field of a request, or nothing when it is missing or not text."""
    value = body.get(name)
    return value if isinstance(value, str) else ""


# =============================================================================
# Core Logic
# =============================================================================

class AuthRoutes:
    """Answers sign-in and settings requests."""

    def __init__(self, auth: AuthService) -> None:
        self._auth = auth

    def session(self, info: RequestInfo, who: Identity | None) -> Reply:
        """Describe the visitor and what they may do. Safe for anyone to read."""
        settings = self._auth.settings
        enabled  = self._auth.enabled_methods()
        return Reply({
            "user"    : who.username if who else None,
            "admin"   : self._auth.is_admin(who),
            "mayView" : self._auth.may_view(who),
            "required": settings["access"]["require_sign_in"],
            "secure"  : info.secure,
            "methods" : [{"id": method, "label": PASSWORD_LABELS[method]}
                         for method in enabled if method in PASSWORD_LABELS],
            "oidc"    : settings["oidc"]["label"] if "oidc" in enabled else None,
            "display" : settings["display"],
        })

    def get_settings(self, who: Identity | None) -> Reply:
        """Return settings for an admin, without any secret."""
        if not self._auth.is_admin(who):
            return problem("Admin sign-in is required.", HTTPStatus.UNAUTHORIZED)
        return Reply({"values": without_secrets(self._auth.settings), "schema": schema()})

    def post(self, path: str, body: dict[str, Any], info: RequestInfo,
             who: Identity | None) -> Reply | None:
        """Answer a POST, or return None when the path is unknown."""
        routes = {
            "/api/logout"       : self._logout,
            "/api/login"        : self._login,
            "/api/setup"        : self._setup,
            "/api/settings"     : self._save,
            "/api/settings/test": self._test,
        }
        route = routes.get(path)
        if route is None:
            return None
        if not info.secure:
            return problem(NOT_SECURE, HTTPStatus.FORBIDDEN)
        try:
            return route(body, info, who)
        except SignInFailed:
            return problem(REFUSED, HTTPStatus.UNAUTHORIZED)
        except TooManyAttempts:
            return problem(PAUSED, HTTPStatus.TOO_MANY_REQUESTS)

    # -- password sign-in -----------------------------------------------------

    def _login(self, body: dict[str, Any], info: RequestInfo, _who: Identity | None) -> Reply:
        try:
            token = self._auth.sign_in(
                text_field(body, "method"), text_field(body, "username"),
                text_field(body, "password"), info.client,
            )
        except MethodUnavailable:
            return problem("That sign-in method is not working right now.",
                           HTTPStatus.SERVICE_UNAVAILABLE)
        return self._signed_in(token, info)

    def _setup(self, body: dict[str, Any], info: RequestInfo, _who: Identity | None) -> Reply:
        return self._signed_in(self._auth.use_setup_code(text_field(body, "code"), info.client),
                               info)

    def _logout(self, _body: dict[str, Any], info: RequestInfo, _who: Identity | None) -> Reply:
        self._auth.sign_out(info.session_token)
        return Reply({}, cookies=[info.set_session("", 0)])

    def _signed_in(self, token: str, info: RequestInfo) -> Reply:
        seconds = self._auth.settings["access"]["session_hours"] * 3600
        return Reply({}, cookies=[info.set_session(token, seconds)])

    # -- settings -------------------------------------------------------------

    def _save(self, body: dict[str, Any], _info: RequestInfo, who: Identity | None) -> Reply:
        if who is None or not self._auth.is_admin(who):
            return problem("Admin sign-in is required.", HTTPStatus.UNAUTHORIZED)
        try:
            restart = self._auth.change_settings(body, who)
        except InvalidSettings as error:
            return Reply({"problems": error.problems}, HTTPStatus.BAD_REQUEST)
        return Reply({"restart": restart})

    def _test(self, body: dict[str, Any], _info: RequestInfo, who: Identity | None) -> Reply:
        if not self._auth.is_admin(who):
            return problem("Admin sign-in is required.", HTTPStatus.UNAUTHORIZED)
        try:
            return Reply({"message": self._auth.test_method(text_field(body, "method"))})
        except MethodUnavailable as error:
            return problem(str(error), HTTPStatus.SERVICE_UNAVAILABLE)

    # -- OpenID Connect -------------------------------------------------------

    def oidc_start(self, info: RequestInfo) -> Reply:
        """Send the browser to the identity provider."""
        if not info.secure or "oidc" not in self._auth.enabled_methods():
            return self._login_page("unavailable")
        try:
            location, state = self._auth.oidc.start(self._auth.settings)
        except MethodUnavailable:
            return self._login_page("unavailable")
        return Reply(status=HTTPStatus.FOUND, location=location, cookies=[info.set_state(state)])

    def oidc_callback(self, info: RequestInfo, query: dict[str, str]) -> Reply:
        """Finish a sign-in that came back from the identity provider."""
        state = query.get("state", "")
        if not info.secure or "oidc" not in self._auth.enabled_methods():
            return self._login_page("unavailable")
        # The cookie shows that this browser is the one that started the sign-in.
        if not state or info.cookies.get(STATE_COOKIE) != state or "code" not in query:
            return self._login_page("failed")
        try:
            identity = self._auth.oidc.finish(self._auth.settings, state, query["code"])
            token    = self._auth.start_session(identity, info.client)
        except SignInFailed as error:
            self._auth.note_failure("oidc", info.client, error)
            return self._login_page("failed")
        except MethodUnavailable as error:
            self._auth.note_failure("oidc", info.client, error)
            return self._login_page("unavailable")

        seconds = self._auth.settings["access"]["session_hours"] * 3600
        return Reply(status=HTTPStatus.FOUND, location="/", cookies=[
            info.set_session(token, seconds), info.set_state(""),
        ])

    @staticmethod
    def _login_page(reason: str) -> Reply:
        query = urllib.parse.urlencode({"problem": reason})
        return Reply(status=HTTPStatus.FOUND, location=f"/login.html?{query}")
