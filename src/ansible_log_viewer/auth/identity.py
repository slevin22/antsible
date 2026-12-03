"""Who signed in, and what the access rules let them do."""

# =============================================================================
# Imports
# =============================================================================

import re

from collections.abc import Iterable
from dataclasses     import dataclass


# =============================================================================
# Constants
# =============================================================================

METHODS = ("pam", "ldap", "oidc", "local")

# method:name, method:@group, or method:* for anyone that method accepts. The method is part
# of every rule so that a name in one system never stands for the same name in another.
RULE = re.compile(rf"^(?P<method>{'|'.join(METHODS)}):(?P<name>\*|@?\S(?:.*\S)?)$")

# Directories compare names without regard to capitals, so "Sam" and "sam" are one account.
CASELESS = frozenset({"ldap"})

SETUP_METHOD = "setup"


# =============================================================================
# Types
# =============================================================================

class SignInFailed(Exception):
    """The credentials were not accepted. The message is for the server's log only."""


class MethodUnavailable(Exception):
    """A sign-in method cannot work right now. The message is safe to show to an admin."""


@dataclass(frozen=True)
class TokenScope:
    """What an API token lets its person do: one organization, at most ``level`` there, and
    (when ``templates`` names any, as "Project/Template") only those templates above viewing.
    """

    token       : str
    name        : str
    organization: str
    level       : str
    templates   : tuple[str, ...] = ()


@dataclass(frozen=True)
class Identity:
    """A person as vouched for by one sign-in method, or by one of their API tokens (``scope``),
    which limits what they may do."""

    method  : str
    username: str
    groups  : frozenset[str] = frozenset()
    scope   : TokenScope | None = None


# =============================================================================
# Core Logic
# =============================================================================

def rule_matches(rule: str, identity: Identity) -> bool:
    """Return whether one access rule covers an identity."""
    match = RULE.match(rule)
    if match is None or match["method"] != identity.method:
        return False
    name = match["name"]
    if name == "*":
        return True

    username, groups = identity.username, identity.groups
    if identity.method in CASELESS:
        name, username = name.lower(), username.lower()
        groups         = frozenset(group.lower() for group in groups)
    if name.startswith("@"):
        return name[1:] in groups
    return name == username


def any_rule_matches(rules: Iterable[str], identity: Identity) -> bool:
    """Return whether any access rule covers an identity."""
    return any(rule_matches(rule, identity) for rule in rules)
