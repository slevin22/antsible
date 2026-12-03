"""Sign-in with an LDAP directory."""

# =============================================================================
# Imports
# =============================================================================

import time

from typing import Any

from ansible_log_viewer.auth.identity import Identity, MethodUnavailable, SignInFailed


# =============================================================================
# Constants
# =============================================================================

NETWORK_SECONDS = 5
ANSWER_SECONDS  = 10
# Every sign-in attempt takes at least this long, so its time says nothing about the account.
PADDED_SECONDS  = 1.0
MEMBER_OF       = "memberOf"


# =============================================================================
# Helpers
# =============================================================================

def load_library() -> Any:
    """Return the python-ldap module, which is needed only when LDAP is used."""
    try:
        import ldap
        import ldap.dn
        import ldap.filter
    except ImportError as error:
        raise MethodUnavailable("LDAP needs python-ldap (package python3-ldap)") from error
    return ldap


def reason(error: Exception) -> str:
    """Return a directory error's name and the library's explanation, when it gives one."""
    details = error.args[0] if error.args and isinstance(error.args[0], dict) else {}
    extra   = details.get("info") or details.get("desc")
    return f"{type(error).__name__}: {extra}" if extra else type(error).__name__


def connect(ldap: Any, settings: dict[str, Any]) -> Any:
    """Return a connection that has verified the server's certificate."""
    connection = ldap.initialize(settings["url"])
    connection.set_option(ldap.OPT_PROTOCOL_VERSION,   ldap.VERSION3)
    connection.set_option(ldap.OPT_REFERRALS,          0)
    connection.set_option(ldap.OPT_NETWORK_TIMEOUT,    NETWORK_SECONDS)
    connection.set_option(ldap.OPT_TIMEOUT,            ANSWER_SECONDS)
    connection.set_option(ldap.OPT_X_TLS_REQUIRE_CERT, ldap.OPT_X_TLS_DEMAND)
    if settings["ca_file"]:
        connection.set_option(ldap.OPT_X_TLS_CACERTFILE, settings["ca_file"])
    connection.set_option(ldap.OPT_X_TLS_NEWCTX, 0)
    if settings["start_tls"]:
        connection.start_tls_s()
    return connection


def search_connection(ldap: Any, settings: dict[str, Any]) -> Any:
    """Return a connection signed in as the search account."""
    connection = connect(ldap, settings)
    if settings["bind_dn"] and not settings["bind_password"]:
        raise MethodUnavailable("LDAP: the search account has no password")
    connection.simple_bind_s(settings["bind_dn"], settings["bind_password"])
    return connection


def find_user(ldap: Any, connection: Any, settings: dict[str, Any], username: str) -> Any:
    """Return the one directory entry a username refers to."""
    escaped = ldap.filter.escape_filter_chars(username)
    query   = settings["user_filter"].replace("{username}", escaped)
    wanted  = [settings["username_attribute"], MEMBER_OF]
    found   = connection.search_s(settings["user_base"], ldap.SCOPE_SUBTREE, query, wanted)
    entries = [(dn, values) for dn, values in found if dn]
    if len(entries) != 1:
        raise SignInFailed(f"{len(entries)} directory entries matched")
    return entries[0]


def attribute(values: dict[str, list[bytes]], name: str) -> list[str]:
    """Return an attribute's values, whatever capitals the server used for its name."""
    for key, items in values.items():
        if key.lower() == name.lower():
            return [item.decode("utf-8", "replace") for item in items]
    return []


def groups_of(ldap: Any, connection: Any, settings: dict[str, Any], entry: Any) -> frozenset[str]:
    """Return every name an entry's groups may be called by in access rules."""
    dn, values = entry
    dns        = attribute(values, MEMBER_OF)
    names      = set()
    if settings["group_filter"] and settings["group_base"]:
        query  = settings["group_filter"].replace("{dn}", ldap.filter.escape_filter_chars(dn))
        wanted = settings["group_name_attribute"]
        found  = connection.search_s(settings["group_base"], ldap.SCOPE_SUBTREE, query, [wanted])
        groups = [(group, details) for group, details in found if group]
        dns   += [group for group, _ in groups]
        # A CN is not unique across a directory, so it is left to the stricter rule below.
        if wanted.lower() != "cn":
            names = {name for _, details in groups for name in attribute(details, wanted)}
    return frozenset(names) | group_names(ldap, settings, dns)


def parsed(ldap: Any, dn: str) -> list[tuple[str, str]]:
    """Return a DN's parts in a form that compares correctly."""
    return [(name.lower(), value.lower()) for part in ldap.dn.str2dn(dn)
            for name, value, _ in part]


def group_names(ldap: Any, settings: dict[str, Any], dns: list[str]) -> frozenset[str]:
    """Return full DNs, plus the CN of each group under the configured base.

    A CN is only unique within one place, so it stands for a group only there.
    """
    base  = parsed(ldap, settings["group_base"]) if settings["group_base"] else None
    names = set(dns)
    for dn in dns:
        parts = parsed(ldap, dn)
        if base and parts[-len(base):] == base and len(parts) == len(base) + 1:
            if parts[0][0] == "cn":
                names.add(ldap.dn.str2dn(dn)[0][0][1])
    return frozenset(names)


# =============================================================================
# Core Logic
# =============================================================================

def authenticate(settings: dict[str, Any], username: str, password: str) -> Identity:
    """Return the identity for a correct password, or raise SignInFailed.

    Every attempt takes at least ``PADDED_SECONDS``, whatever its outcome: an unknown name is
    found out sooner than a wrong password (the directory is searched first), and the
    difference would otherwise tell a patient guesser which names exist."""
    started = time.monotonic()
    try:
        return _authenticate(settings, username, password)
    finally:
        time.sleep(max(0.0, PADDED_SECONDS - (time.monotonic() - started)))


def _authenticate(settings: dict[str, Any], username: str, password: str) -> Identity:
    # Servers treat a bind with an empty password as anonymous and report success.
    if not username or not password:
        raise SignInFailed("empty credentials")

    ldap = load_library()
    try:
        connection = search_connection(ldap, settings)
        entry      = find_user(ldap, connection, settings, username)
    except ldap.LDAPError as error:
        raise MethodUnavailable(f"LDAP search failed: {reason(error)}") from error
    try:
        connect(ldap, settings).simple_bind_s(entry[0], password)
    except ldap.LDAPError as error:
        raise SignInFailed(reason(error)) from error

    names = attribute(entry[1], settings["username_attribute"])
    if len(names) != 1:
        raise SignInFailed(f"the entry has {len(names)} values for the username attribute")
    try:
        groups = groups_of(ldap, connection, settings, entry)
    except ldap.LDAPError as error:
        raise MethodUnavailable(f"LDAP group search failed: {reason(error)}") from error
    return Identity("ldap", names[0], groups)


def test(settings: dict[str, Any]) -> str:
    """Connect and read the user base, for the settings page."""
    ldap = load_library()
    try:
        connection = search_connection(ldap, settings)
        connection.search_s(settings["user_base"], ldap.SCOPE_BASE, "(objectClass=*)", ["1.1"])
    except ldap.LDAPError as error:
        raise MethodUnavailable(f"LDAP: {reason(error)}") from error
    return "Connected, signed in with the search account, and found the user base."
