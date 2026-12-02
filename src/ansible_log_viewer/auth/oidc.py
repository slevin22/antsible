"""Sign-in with an OpenID Connect provider: authorization code flow with PKCE."""

# =============================================================================
# Imports
# =============================================================================

import base64
import hashlib
import json
import secrets
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from collections import OrderedDict
from dataclasses import dataclass
from typing      import Any

from ansible_log_viewer.auth.identity import Identity, MethodUnavailable, SignInFailed
from ansible_log_viewer.auth.settings import Settings, is_safe_url


# =============================================================================
# Constants
# =============================================================================

CALLBACK_PATH    = "/auth/oidc/callback"
DISCOVERY_PATH   = "/.well-known/openid-configuration"
TIMEOUT_SECONDS  = 10
MAX_BYTES        = 1_000_000
PENDING_SECONDS  = 600
MAX_PENDING      = 500
CLOCK_LEEWAY     = 60
RANDOM_BYTES     = 32

# Only signatures made with the provider's private key. Symmetric algorithms and "none" are
# absent on purpose.
ALGORITHMS = ["RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "EdDSA"]


# =============================================================================
# Types
# =============================================================================

@dataclass(frozen=True)
class Pending:
    """A sign-in that has been sent to the provider and not yet come back."""

    nonce   : str
    verifier: str
    expires : float


class NoRedirects(urllib.request.HTTPRedirectHandler):
    """Refuse redirects, so a request with credentials only goes where it was aimed."""

    def redirect_request(self, *_: Any, **__: Any) -> None:
        """Return nothing, which makes the opener report the redirect as an error."""
        return None


# =============================================================================
# Helpers
# =============================================================================

def load_library() -> Any:
    """Return the PyJWT module, which is needed only when OpenID Connect is used."""
    try:
        import cryptography  # noqa: F401
        import jwt
    except ImportError as error:
        raise MethodUnavailable("OpenID Connect needs PyJWT and cryptography "
                                "(packages python3-jwt and python3-cryptography)") from error
    return jwt


def fetch_json(url: str, ca_file: str, data: dict[str, str] | None = None,
               authorization: str | None = None) -> dict[str, Any]:
    """Request JSON from the provider over a verified connection."""
    if not is_safe_url(url):
        raise MethodUnavailable("the provider named an address that is not HTTPS")

    request = urllib.request.Request(url, headers={"Accept": "application/json"})  # noqa: S310
    if data is not None:
        request.data = urllib.parse.urlencode(data).encode()
    if authorization:
        request.add_header("Authorization", authorization)

    context = ssl.create_default_context(cafile=ca_file or None)
    opener  = urllib.request.build_opener(
        NoRedirects, urllib.request.HTTPSHandler(context=context),
    )
    try:
        with opener.open(request, timeout=TIMEOUT_SECONDS) as response:
            body = json.loads(response.read(MAX_BYTES))
    except urllib.error.HTTPError as error:
        raise MethodUnavailable(f"the provider answered {error.code}") from error
    except (OSError, ValueError) as error:
        raise MethodUnavailable(f"cannot reach the provider ({type(error).__name__})") from error
    if not isinstance(body, dict):
        raise MethodUnavailable("the provider's answer was not an object")
    return body


def discover(settings: dict[str, Any]) -> dict[str, Any]:
    """Return the provider's description of itself, checked against the configured issuer."""
    issuer   = settings["issuer"]
    document = fetch_json(issuer.rstrip("/") + DISCOVERY_PATH, settings["ca_file"])
    if document.get("issuer") != issuer:
        raise MethodUnavailable(f"the provider calls itself {document.get('issuer')!r}; the "
                                "issuer setting must match exactly, including any final /")
    for name in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
        if not is_safe_url(str(document.get(name, ""))):
            raise MethodUnavailable(f"the provider's {name} is missing or not HTTPS")
    return document


def challenge(verifier: str) -> str:
    """Return the PKCE challenge for a verifier."""
    hashed = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(hashed).rstrip(b"=").decode()


def basic_authorization(client_id: str, client_secret: str) -> str:
    """Return an HTTP Basic header value as OAuth defines it."""
    pair = ":".join(urllib.parse.quote(part, safe="") for part in (client_id, client_secret))
    return "Basic " + base64.b64encode(pair.encode()).decode()


def redirect_uri(settings: Settings) -> str:
    """Return where the provider sends the browser back to."""
    return settings["https"]["public_url"].rstrip("/") + CALLBACK_PATH


def group_list(value: Any) -> frozenset[str]:
    """Return a groups claim as names; some providers send a single string."""
    if isinstance(value, str):
        return frozenset({value})
    if isinstance(value, list):
        return frozenset(item for item in value if isinstance(item, str))
    return frozenset()


# =============================================================================
# Core Logic
# =============================================================================

class OidcFlow:
    """Starts sign-ins and finishes the ones that come back."""

    def __init__(self) -> None:
        self._lock    = threading.Lock()
        self._pending : OrderedDict[str, Pending] = OrderedDict()

    def start(self, settings: Settings) -> tuple[str, str]:
        """Return the provider address to send the browser to, and the state to expect."""
        load_library()
        oidc     = settings["oidc"]
        document = discover(oidc)
        state    = secrets.token_urlsafe(RANDOM_BYTES)
        pending  = Pending(
            nonce    = secrets.token_urlsafe(RANDOM_BYTES),
            verifier = secrets.token_urlsafe(RANDOM_BYTES),
            expires  = time.monotonic() + PENDING_SECONDS,
        )
        with self._lock:
            self._pending[state] = pending
            while len(self._pending) > MAX_PENDING:
                self._pending.popitem(last=False)

        query = urllib.parse.urlencode({
            "response_type"        : "code",
            "client_id"            : oidc["client_id"],
            "redirect_uri"         : redirect_uri(settings),
            "scope"                : oidc["scopes"],
            "state"                : state,
            "nonce"                : pending.nonce,
            "code_challenge"       : challenge(pending.verifier),
            "code_challenge_method": "S256",
        })
        endpoint  = document["authorization_endpoint"]
        separator = "&" if "?" in endpoint else "?"
        return f"{endpoint}{separator}{query}", state

    def finish(self, settings: Settings, state: str, code: str) -> Identity:
        """Return the identity for a returned sign-in. Each state works once."""
        with self._lock:
            pending = self._pending.pop(state, None)
        if pending is None or pending.expires < time.monotonic():
            raise SignInFailed("unknown or expired sign-in attempt")

        oidc     = settings["oidc"]
        document = discover(oidc)
        tokens   = self._exchange(settings, document, code, pending)
        claims   = self._verified_claims(oidc, document, tokens, pending)
        claims   = self._with_userinfo(oidc, document, tokens, claims)
        return self._identity(oidc, claims)

    @staticmethod
    def _exchange(settings: Settings, document: dict[str, Any], code: str,
                  pending: Pending) -> dict[str, Any]:
        oidc = settings["oidc"]
        data = {
            "grant_type"   : "authorization_code",
            "code"         : code,
            "redirect_uri" : redirect_uri(settings),
            "code_verifier": pending.verifier,
        }
        methods       = document.get("token_endpoint_auth_methods_supported",
                                     ["client_secret_basic"])
        authorization = None
        if not oidc["client_secret"]:
            data["client_id"] = oidc["client_id"]
        elif "client_secret_basic" in methods:
            authorization = basic_authorization(oidc["client_id"], oidc["client_secret"])
        else:
            data |= {"client_id": oidc["client_id"], "client_secret": oidc["client_secret"]}
        return fetch_json(document["token_endpoint"], oidc["ca_file"], data, authorization)

    @staticmethod
    def _verified_claims(oidc: dict[str, Any], document: dict[str, Any],
                         tokens: dict[str, Any], pending: Pending) -> dict[str, Any]:
        jwt      = load_library()
        id_token = tokens.get("id_token")
        if not isinstance(id_token, str):
            raise SignInFailed("the provider sent no ID token")
        try:
            keys   = jwt.PyJWKSet.from_dict(fetch_json(document["jwks_uri"], oidc["ca_file"]))
            header = jwt.get_unverified_header(id_token)
            usable = [key for key in keys.keys if key.key_id == header.get("kid")]
            if len(usable) != 1:
                raise SignInFailed("no single signing key matches the ID token")
            claims = jwt.decode(
                id_token, usable[0], algorithms=ALGORITHMS, audience=oidc["client_id"],
                issuer=oidc["issuer"], leeway=CLOCK_LEEWAY,
                options={"require": ["exp", "iat", "iss", "aud", "sub"]},
            )
        except jwt.PyJWTError as error:
            raise SignInFailed(f"ID token rejected: {type(error).__name__}") from error

        if not secrets.compare_digest(str(claims.get("nonce", "")), pending.nonce):
            raise SignInFailed("the ID token belongs to another sign-in attempt")
        if claims.get("azp", oidc["client_id"]) != oidc["client_id"]:
            raise SignInFailed("the ID token was issued to another application")
        return dict(claims)

    @staticmethod
    def _with_userinfo(oidc: dict[str, Any], document: dict[str, Any],
                       tokens: dict[str, Any], claims: dict[str, Any]) -> dict[str, Any]:
        # Some providers put profile and group claims only in the user information answer.
        wanted   = {oidc["username_claim"], oidc["groups_claim"]}
        endpoint = document.get("userinfo_endpoint")
        if wanted <= claims.keys() or not endpoint or not tokens.get("access_token"):
            return claims
        extra = fetch_json(endpoint, oidc["ca_file"],
                           authorization=f"Bearer {tokens['access_token']}")
        if extra.get("sub") != claims["sub"]:
            raise SignInFailed("user information is about someone else")
        return {**extra, **claims}

    @staticmethod
    def _identity(oidc: dict[str, Any], claims: dict[str, Any]) -> Identity:
        name     = oidc["username_claim"]
        username = claims.get(name)
        if not isinstance(username, str) or not username:
            raise SignInFailed(f"the provider sent no {name} claim")
        # An unverified address may be one the person simply typed in.
        if name == "email" and claims.get("email_verified") is not True:
            raise SignInFailed("the email address is not verified")
        return Identity("oidc", username, group_list(claims.get(oidc["groups_claim"])))


def test(settings: dict[str, Any]) -> str:
    """Read the provider's description of itself, for the settings page."""
    load_library()
    discover(settings)
    return "Reached the provider, and its issuer matches. Sign in to test the rest."
