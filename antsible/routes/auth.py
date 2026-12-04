"""Web routes for signing in and changing settings."""

# =============================================================================
# Imports
# =============================================================================

import logging
import re
import urllib.parse

from dataclasses import dataclass, field
from http        import HTTPStatus
from typing      import Any

from antsible.auth          import mail
from antsible.auth.identity import METHODS, Identity, MethodUnavailable, SignInFailed
from antsible.auth.local    import EMAIL, AccountProblem, password_problem
from antsible.auth.service  import AuthService, TooManyAttempts
from antsible.auth.settings import InvalidSettings, schema, without_secrets
from antsible.request_info  import STATE_COOKIE, RequestInfo


# =============================================================================
# Constants
# =============================================================================

LOGGER          = logging.getLogger(__name__)
PASSWORD_LABELS = {"pam": "System account", "ldap": "Directory account", "local": "Local account"}
REFUSED         = "Sign-in failed."
NOT_SECURE      = "Signing in needs HTTPS. This page was opened over an unencrypted connection."
PAUSED          = "Too many attempts. Try again in a few minutes."
# Where signing in may return to: one of Antsible's own pages (or Home), with its query and
# fragment; never another site or a path that leaves the page folder.
OWN_PAGE        = re.compile(r"(?:[a-z][a-z-]*\.html)?(?:\?[^#\s\\]*)?(?:#[^\s\\]*)?")
# The single sign-on state cookie carries the page to return to after it, after this mark.
NEXT_MARK       = "."
# Changing secrets, who may do what, or how people sign in needs a sign-in this recent.
RECENT_SIGN_IN_SECONDS = 15 * 60
SIGN_IN_AGAIN_SETTINGS = ("Sign in again to change how people sign in; your sign-in is more "
                          "than 15 minutes old.")
# Settings and accounts: who may sign in, and how.
NEEDS_RECENT_SIGN_IN = frozenset({"/api/settings", "/api/accounts/save", "/api/accounts/delete",
                                  "/api/accounts/temporary", "/api/accounts/email-reset",
                                  "/api/accounts/sign-out"})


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
            "method"  : who.method if who else None,
            "mustChangePassword": self._auth.needs_new_password(who),
            "canResetPassword"  : "local" in enabled and mail.is_ready(settings["smtp"]),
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
            "/api/setup/admin"  : self._first_admin,
            "/api/settings"     : self._save,
            "/api/settings/test": self._test,
            "/api/settings/test-email": self._test_email,
            "/api/account/password"   : self._change_password,
            "/api/password/forgot"    : self._forgot,
            "/api/password/reset"     : self._reset,
            "/api/accounts/save"      : self._save_account,
            "/api/accounts/delete"    : self._delete_account,
            "/api/accounts/temporary" : self._temporary_password,
            "/api/accounts/email-reset": self._email_reset,
            "/api/accounts/sign-out"  : self._sign_out_everywhere,
        }
        route = routes.get(path)
        if route is None:
            return None
        if not info.secure:
            return problem(NOT_SECURE, HTTPStatus.FORBIDDEN)
        if path in NEEDS_RECENT_SIGN_IN and self._signed_in_long_ago(info, who):
            return Reply({"error": SIGN_IN_AGAIN_SETTINGS, "sign_in_again": True},
                         HTTPStatus.FORBIDDEN)
        try:
            return route(body, info, who)
        except SignInFailed:
            return problem(REFUSED, HTTPStatus.UNAUTHORIZED)
        except TooManyAttempts:
            return problem(PAUSED, HTTPStatus.TOO_MANY_REQUESTS)
        except AccountProblem as error:
            return problem(str(error), HTTPStatus.UNPROCESSABLE_ENTITY)
        except MethodUnavailable as error:
            return problem(str(error), HTTPStatus.SERVICE_UNAVAILABLE)
        except InvalidSettings as error:
            return Reply({"error": " ".join(error.problems), "problems": error.problems},
                         HTTPStatus.BAD_REQUEST)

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
        reply = self._signed_in(token, info)
        reply.body = {"mustChangePassword": self._auth.needs_new_password(
            self._auth.identify(token))}
        return reply

    def _setup(self, body: dict[str, Any], info: RequestInfo, _who: Identity | None) -> Reply:
        return self._signed_in(self._auth.use_setup_code(text_field(body, "code"), info.client),
                               info)

    def _first_admin(self, body: dict[str, Any], info: RequestInfo,
                     who: Identity | None) -> Reply:
        """A setup-code session makes the first administrator and is swapped for its sign-in."""
        if who is None:
            return problem("Enter the setup code first.", HTTPStatus.UNAUTHORIZED)
        token = self._auth.make_first_admin(text_field(body, "username").strip().lower(),
                                            text_field(body, "name").strip(),
                                            text_field(body, "password"), who, info.client)
        self._auth.sign_out(info.session_token)
        return self._signed_in(token, info)

    def _logout(self, _body: dict[str, Any], info: RequestInfo, _who: Identity | None) -> Reply:
        self._auth.sign_out(info.session_token)
        return Reply({}, cookies=[info.set_session("", 0)])

    def _signed_in_long_ago(self, info: RequestInfo, who: Identity | None) -> bool:
        """Whether a signed-in person's sign-in is too old for changing how people sign in.
        With sign-in turned off there is no one to ask; a token is never a recent sign-in."""
        if not self._auth.settings["access"]["require_sign_in"] or who is None:
            return False
        age = None if who.scope is not None else self._auth.signed_in_for(info.session_token)
        return age is None or age > RECENT_SIGN_IN_SECONDS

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

    def _test_email(self, body: dict[str, Any], _info: RequestInfo,
                    who: Identity | None) -> Reply:
        if not self._auth.is_admin(who):
            return problem("Admin sign-in is required.", HTTPStatus.UNAUTHORIZED)
        to = text_field(body, "to").strip()
        if not EMAIL.match(to):
            return problem("Give an address to send the test to.", HTTPStatus.UNPROCESSABLE_ENTITY)
        mail.send(self._auth.settings["smtp"], to, "Antsible test email",
                  "This is a test from Antsible. Email works.\n")
        return Reply({"message": f"Sent to {to}."})

    # -- local accounts -------------------------------------------------------

    def accounts(self, who: Identity | None) -> Reply:
        """Every local account, for admins. Never a hash."""
        if not self._auth.is_admin(who):
            return problem("Admin sign-in is required.", HTTPStatus.UNAUTHORIZED)
        return Reply({"accounts": [self._account_view(account)
                                   for account in self._auth.accounts.accounts()],
                      "enabled": "local" in self._auth.enabled_methods(),
                      "email": mail.is_ready(self._auth.settings["smtp"]),
                      "signed_in": self._auth.signed_in(),
                      "rules": {"allow": self._auth.settings["access"]["allow"],
                                "admins": self._auth.settings["access"]["admins"]}})

    def _account_view(self, account: Any) -> dict[str, Any]:
        """An account as the Accounts tab shows it, with whether it is an administrator and
        whether through its own rule (the one its Administrator box switches)."""
        admin, own_rule = self._auth.local_admin(account.username)
        return {**account.view(), "admin": admin, "admin_rule": own_rule}

    def _change_password(self, body: dict[str, Any], info: RequestInfo,
                         who: Identity | None) -> Reply:
        if who is None:
            return problem("Sign in first.", HTTPStatus.UNAUTHORIZED)
        self._auth.change_own_password(who, info.session_token, text_field(body, "current"),
                                       text_field(body, "password"))
        return Reply({"changed": True})

    def _forgot(self, body: dict[str, Any], info: RequestInfo, _who: Identity | None) -> Reply:
        self._auth.forgot_password(text_field(body, "username"), info.client)
        return Reply({"message": "If that account has an email address, a link is on its way. "
                                 "It works once, for 30 minutes."})

    def _reset(self, body: dict[str, Any], info: RequestInfo, _who: Identity | None) -> Reply:
        self._auth.finish_reset(text_field(body, "token"), text_field(body, "password"),
                                info.client)
        return Reply({"changed": True})

    def _admin(self, who: Identity | None) -> Identity:
        if who is None or not self._auth.is_admin(who):
            raise AccountProblem("Admin sign-in is required.")
        return who

    def _save_account(self, body: dict[str, Any], _info: RequestInfo,
                      who: Identity | None) -> Reply:
        admin    = self._admin(who)
        username = text_field(body, "username").strip().lower()
        password = text_field(body, "password")
        # The password is checked before anything is saved, so a refused one leaves no account
        # behind without a password.
        refused = password_problem(password, username) if password else None
        if refused:
            raise AccountProblem(refused)
        account = self._auth.accounts.save(username, text_field(body, "name").strip(),
                                           text_field(body, "email").strip(),
                                           body.get("disabled") is True)
        if password:
            self._auth.set_password_for(username, password, body.get("must_change") is True,
                                        admin)
        if isinstance(body.get("admin"), bool):
            self._auth.set_local_admin(username, body["admin"], admin)
        if account.disabled:
            self._auth.end_sessions_of(Identity("local", account.username))
        LOGGER.info("Local account %r saved by %s:%r", account.username, admin.method,
                    admin.username)
        return Reply({"account": self._account_view(self._auth.accounts.get(username)
                                                     or account)})

    def _delete_account(self, body: dict[str, Any], _info: RequestInfo,
                        who: Identity | None) -> Reply:
        admin = self._admin(who)
        username = text_field(body, "username")
        if not self._auth.accounts.delete(username):
            return problem("There is no such account.", HTTPStatus.NOT_FOUND)
        self._auth.end_sessions_of(Identity("local", username))
        LOGGER.info("Local account %r deleted by %s:%r", username, admin.method, admin.username)
        return Reply({"deleted": username})

    def _temporary_password(self, body: dict[str, Any], _info: RequestInfo,
                            who: Identity | None) -> Reply:
        admin = self._admin(who)
        password = self._auth.set_temporary_password(text_field(body, "username"), admin)
        return Reply({"password": password})

    def _email_reset(self, body: dict[str, Any], _info: RequestInfo,
                     who: Identity | None) -> Reply:
        self._admin(who)
        self._auth.email_reset(text_field(body, "username"))
        return Reply({"message": "A link to choose a password was emailed."})

    def _sign_out_everywhere(self, body: dict[str, Any], _info: RequestInfo,
                             who: Identity | None) -> Reply:
        admin  = self._admin(who)
        method = text_field(body, "method")
        if method not in METHODS:
            return problem("Name how they signed in.", HTTPStatus.UNPROCESSABLE_ENTITY)
        ended = self._auth.end_sessions_of(Identity(method, text_field(body, "username")))
        LOGGER.info("%s:%r signed out %s:%r everywhere (%d browsers)", admin.method,
                    admin.username, method, text_field(body, "username"), ended)
        return Reply({"signed_out": ended})

    # -- OpenID Connect -------------------------------------------------------

    def oidc_start(self, info: RequestInfo, query: dict[str, str] | None = None) -> Reply:
        """Send the browser to the identity provider, remembering the page to come back to."""
        if not info.secure or "oidc" not in self._auth.enabled_methods():
            return self._login_page("unavailable")
        try:
            location, state = self._auth.oidc.start(self._auth.settings)
        except MethodUnavailable:
            return self._login_page("unavailable")
        back = own_page((query or {}).get("next", ""))
        kept = f"{state}{NEXT_MARK}{urllib.parse.quote(back, safe='')}" if back else state
        return Reply(status=HTTPStatus.FOUND, location=location, cookies=[info.set_state(kept)])

    def oidc_callback(self, info: RequestInfo, query: dict[str, str]) -> Reply:
        """Finish a sign-in that came back from the identity provider."""
        state = query.get("state", "")
        if not info.secure or "oidc" not in self._auth.enabled_methods():
            return self._login_page("unavailable")
        kept, _, back = info.cookies.get(STATE_COOKIE, "").partition(NEXT_MARK)
        # The cookie shows that this browser is the one that started the sign-in.
        if not state or kept != state or "code" not in query:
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
        return Reply(status=HTTPStatus.FOUND,
                     location="/" + own_page(urllib.parse.unquote(back)), cookies=[
            info.set_session(token, seconds), info.set_state(""),
        ])

    @staticmethod
    def _login_page(reason: str) -> Reply:
        query = urllib.parse.urlencode({"problem": reason})
        return Reply(status=HTTPStatus.FOUND, location=f"/login.html?{query}")


def own_page(address: str) -> str:
    """``address`` when it is one of Antsible's own pages to return to after signing in, else
    an empty text (Home)."""
    return address if OWN_PAGE.fullmatch(address) else ""


def sign_in_address(path: str, query: str) -> str:
    """The sign-in page, told to come back to ``path`` (with its query) afterwards."""
    back = own_page(path.lstrip("/") + (f"?{query}" if query else ""))
    return "/login.html" + (f"?{urllib.parse.urlencode({'next': back})}" if back else "")
