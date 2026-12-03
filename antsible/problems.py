"""Refusals as problem details (RFC 9457, ``application/problem+json``).

Every reply with an error status is sent this way, from one place: a ``title`` for its kind, the
``status``, a ``detail`` safe to show (the message the route gave), a fixed ``code`` a page or a
script can act on, and, where the Guide explains what to do, a ``help`` link to it. ``error``
repeats the detail for the pages, which read it; anything else the route gave (the config
problems a save would leave, say) is kept beside them.
"""

# =============================================================================
# Imports
# =============================================================================

from http   import HTTPStatus
from typing import Any


# =============================================================================
# Constants
# =============================================================================

CONTENT_TYPE = "application/problem+json"
TYPE_PREFIX  = "tag:antsible,2026:problem:"

# The code for each status, when the route gave none.
CODES: dict[int, str] = {
    400: "invalid-request",
    401: "sign-in-required",
    403: "not-allowed",
    404: "not-found",
    405: "method-not-allowed",
    409: "conflict",
    411: "length-required",
    413: "too-large",
    415: "unsupported-type",
    422: "invalid-request",
    429: "too-many-requests",
    500: "server-error",
    502: "upstream-failed",
    503: "unavailable",
}

# Codes with a Guide section that says what to do.
HELP: dict[str, str] = {
    "sign-in-required"  : "guide.html#accounts/who-may-sign-in",
    "sign-in-again"     : "guide.html#accounts",
    "not-allowed"       : "guide.html#organizations/grants",
    "config-problems"   : "guide.html#config-files/how-files-are-read",
    "too-many-requests" : "guide.html#security",
    "cross-site"        : "guide.html#api/signing-your-requests",
    "not-for-tokens"    : "guide.html#accounts/api-tokens",
    "bad-token"         : "guide.html#accounts/api-tokens",
}


# =============================================================================
# Core Logic
# =============================================================================

def code_of(body: dict[str, Any], status: int) -> str:
    """The problem's code: the route's own, then what its body says, then its status's."""
    given = body.get("code")
    if isinstance(given, str) and given:
        return given
    if body.get("sign_in_again"):
        return "sign-in-again"
    if body.get("problems"):
        return "config-problems"
    return CODES.get(status, "server-error" if status >= 500 else "invalid-request")


def is_problem(body: Any, status: int) -> bool:
    """Whether a reply is a refusal to send as problem details."""
    return status >= 400 and isinstance(body, dict) and isinstance(body.get("error"), str)


def as_problem(body: dict[str, Any], status: int) -> dict[str, Any]:
    """A refusal's body as problem details, keeping what the route gave."""
    code   = code_of(body, status)
    phrase = HTTPStatus(status).phrase if status in HTTPStatus._value2member_map_ else "Error"
    found  = {"type": f"{TYPE_PREFIX}{code}", "title": phrase, "status": status,
              "detail": body["error"], "code": code}
    if code in HELP:
        found["help"] = HELP[code]
    return {**body, **found}
