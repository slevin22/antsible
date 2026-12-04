"""Stored settings: their fields, defaults, validation, and file."""

# =============================================================================
# Imports
# =============================================================================

import copy
import ipaddress
import json
import os
import re
import ssl
import tempfile
import urllib.parse

from dataclasses import dataclass
from pathlib     import Path
from typing      import Any

from antsible.auth.tls      import self_signed
from antsible.auth.identity import METHODS, RULE


# =============================================================================
# Constants
# =============================================================================

SETTINGS_FILE   = "settings.json"
PRIVATE_DIR     = 0o700
PRIVATE_FILE    = 0o600
MAX_TEXT        = 2000
SERVICE_NAME    = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

# Stored values that now go by another name.
RENAMED = {("display", "view", "tasks"): "log"}

LOOPBACK_NAMES = frozenset({"localhost", "127.0.0.1", "::1"})
NEEDS_RESTART  = ("certificate", "key")


# =============================================================================
# Types
# =============================================================================

@dataclass(frozen=True)
class Field:
    """One setting as it is stored, checked, and drawn on the settings page."""

    label  : str
    default: Any
    help   : str                   = ""
    secret : bool                  = False
    choices: tuple[str, ...]       = ()
    limits : tuple[int, int] | None = None


Settings = dict[str, dict[str, Any]]


class InvalidSettings(Exception):
    """Settings that cannot be used, with one message per problem."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


# =============================================================================
# Fields
# =============================================================================

RULE_HELP = ("One rule per line: pam:sam or oidc:sam (a user; for single sign-on, the provider's "
             "username claim), ldap:@admins or oidc:@admins (a group), or oidc:* (anyone who can "
             "sign in that way).")

SECTIONS: dict[str, str] = {
    "display": "Display",
    "access" : "Access",
    "https"  : "HTTPS",
    "pam"    : "PAM",
    "ldap"   : "LDAP",
    "oidc"   : "OpenID Connect",
    "local"  : "Local accounts",
    "smtp"   : "Email",
}

FIELDS: dict[str, dict[str, Field]] = {
    "display": {
        "view"        : Field("First view", "log", choices=("log", "latest")),
        "follow"      : Field("Follow new lines", True),
        "show_skipped": Field("Show skipped", False),
        "refresh_ms"  : Field("Refresh during a run (ms)", 800, limits=(250, 60000)),
    },
    "access": {
        "require_sign_in": Field("Require sign-in", True,
                                 "Off means anyone who can reach this page can read runs."),
        "session_hours"  : Field("Sign-in lasts (hours)", 8, limits=(1, 720)),
        "idle_minutes"   : Field("Signed out after no use for (minutes)", 120, limits=(0, 10080),
                                 help="A browser left unused this long must sign in again; 0 "
                                      "for no limit. An open page that refreshes itself counts "
                                      "as use."),
        "allow"          : Field("Who may sign in and view", [], RULE_HELP),
        "admins"         : Field("Administrators", ["local:admin"],
                                 "Who may also change these settings and accounts, and do anything "
                                 "in every organization. Same format, but * is not accepted here; "
                                 "they need not be in the box above too."),
    },
    "https": {
        "public_url"     : Field("Public address", "",
                                 "As typed in a browser, such as https://antsible.example.com. "
                                 "Required for OpenID Connect."),
        "certificate"    : Field("Certificate file", "", "PEM file on the server. Empty: a "
                                 "self-signed one Antsible makes (see below)."),
        "key"            : Field("Key file", "", "PEM file on the server."),
        "self_signed"    : Field("Self-signed when no certificate is set", True,
                                 "Antsible makes a certificate for this host and serves HTTPS "
                                 "with it; browsers warn until a real one is set above. Turn "
                                 "off only behind a reverse proxy that terminates HTTPS."),
        "trusted_proxies": Field("Trusted reverse proxies", [],
                                 "One IP address per line. Only these may say a request "
                                 "arrived over HTTPS."),
    },
    "pam": {
        "enabled": Field("Enabled", False),
        "service": Field("PAM service", "login", "A file name in /etc/pam.d."),
    },
    "ldap": {
        "enabled"           : Field("Enabled", False),
        "url"               : Field("Server", "", "ldaps://host, or ldap://host with StartTLS."),
        "start_tls"         : Field("Use StartTLS", False, "For ldap:// addresses."),
        "ca_file"           : Field("CA file", "", "Only for a private certificate authority."),
        "bind_dn"           : Field("Search account DN", "", "Empty searches anonymously."),
        "bind_password"     : Field("Search account password", "", secret=True),
        "user_base"         : Field("User base DN", ""),
        "user_filter"       : Field("User filter", "(uid={username})"),
        "username_attribute": Field("Username attribute", "uid"),
        "group_base"        : Field("Group base DN", "",
                                    "Groups under here can be named by their CN in rules. "
                                    "Others need their full DN."),
        "group_filter"      : Field("Group filter", "",
                                    "Only when users have no memberOf, such as (member={dn})."),
        "group_name_attribute": Field("Group name attribute", "cn",
                                      "Any other choice must be unique among the groups the "
                                      "filter finds, as sAMAccountName is in a domain."),
    },
    "local": {
        "enabled": Field("Enabled", True, "Accounts kept by Antsible itself, made under "
                         "Settings, Accounts. Their passwords are hashed, never stored."),
    },
    "smtp": {
        "enabled" : Field("Enabled", False, "For password reset links, and alerts later."),
        "host"    : Field("Server", "", "Such as smtp.example.com"),
        "port"    : Field("Port", 587, limits=(1, 65535)),
        "security": Field("Encryption", "starttls", "STARTTLS (usually port 587), TLS (465), "
                          "or none, which is allowed only to this machine.",
                          choices=("starttls", "tls", "none")),
        "username": Field("Username", "", "Empty sends without signing in."),
        "password": Field("Password", "", secret=True),
        "sender"  : Field("From address", "", "Such as Antsible <antsible@example.com>"),
    },
    "oidc": {
        "enabled"       : Field("Enabled", False),
        "label"         : Field("Button text", "Sign in with SSO"),
        "issuer"        : Field("Issuer", "", "Exactly as the provider's discovery page shows."),
        "client_id"     : Field("Client ID", ""),
        "client_secret" : Field("Client secret", "", secret=True),
        "scopes"        : Field("Scopes", "openid profile email"),
        "username_claim": Field("Username claim", "preferred_username"),
        "groups_claim"  : Field("Groups claim", "groups"),
        "ca_file"       : Field("CA file", "", "Only for a private certificate authority."),
    },
}


# =============================================================================
# Helpers
# =============================================================================

def defaults() -> Settings:
    """Return settings with every field at its default."""
    return {section: {name: copy.copy(field.default) for name, field in fields.items()}
            for section, fields in FIELDS.items()}


def with_current_names(stored: Any) -> Any:
    """Return stored settings with renamed values brought up to date."""
    for (section, name, old), new in RENAMED.items():
        values = stored.get(section) if isinstance(stored, dict) else None
        if isinstance(values, dict) and values.get(name) == old:
            values[name] = new
    return stored


def is_loopback_url(url: str) -> bool:
    """Return whether a URL points at this machine: a loopback name or address, or a name under
    .localhost, which always means this machine (RFC 6761)."""
    host = urllib.parse.urlsplit(url).hostname or ""
    return host in LOOPBACK_NAMES or host.endswith(".localhost")


def is_safe_url(url: str) -> bool:
    """Return whether a URL is HTTPS, or plain HTTP that never leaves this machine."""
    parts = urllib.parse.urlsplit(url)
    if not parts.hostname:
        return False
    return parts.scheme == "https" or (parts.scheme == "http" and is_loopback_url(url))


def is_address(text: str) -> bool:
    """Return whether text is an IP address."""
    try:
        ipaddress.ip_address(text)
    except ValueError:
        return False
    return True


def check_value(field: Field, value: Any) -> str | None:
    """Return what is wrong with one value, if anything."""
    expected = type(field.default)
    if type(value) is not expected:
        return f"must be {expected.__name__}"
    if isinstance(value, list):
        if not all(isinstance(item, str) and len(item) <= MAX_TEXT for item in value):
            return "must be a list of short lines"
    if isinstance(value, str) and (len(value) > MAX_TEXT or any(c in value for c in "\n\r\0")):
        return "must be one short line"
    if field.choices and value not in field.choices:
        return f"must be one of {', '.join(field.choices)}"
    if field.limits and not field.limits[0] <= value <= field.limits[1]:
        return f"must be from {field.limits[0]} to {field.limits[1]}"
    return None


# =============================================================================
# Validation
# =============================================================================

def check_access(settings: Settings) -> list[str]:
    """Return problems with the access section."""
    access   = settings["access"]
    problems = [f"Access: {rule!r} is not a rule such as pam:sam or oidc:@admins"
                for rule in [*access["allow"], *access["admins"]] if not RULE.match(rule)]
    problems += [f"Access: {rule!r} would make everyone an admin"
                 for rule in access["admins"] if rule.endswith(":*")]
    if not access["require_sign_in"]:
        return problems

    enabled = [method for method in METHODS if settings[method]["enabled"]]
    if not enabled:
        problems.append("Access: requiring sign-in needs an enabled sign-in method")
    if not any(rule.split(":", 1)[0] in enabled for rule in access["admins"]):
        problems.append("Access: requiring sign-in needs an admin who uses an enabled method")
    return problems


def check_https(settings: Settings) -> list[str]:
    """Return problems with the HTTPS section."""
    https    = settings["https"]
    problems = [f"HTTPS: {item!r} is not an IP address"
                for item in https["trusted_proxies"] if not is_address(item)]
    if https["public_url"] and not is_safe_url(https["public_url"]):
        problems.append("HTTPS: the public address must start with https://")
    if bool(https["certificate"]) != bool(https["key"]):
        problems.append("HTTPS: set both the certificate and the key, or neither")
    elif https["certificate"]:
        try:
            tls_context(settings)
        except (OSError, ssl.SSLError) as error:
            problems.append(f"HTTPS: cannot use the certificate and key ({type(error).__name__})")
    return problems


def check_pam(settings: Settings) -> list[str]:
    """Return problems with the PAM section."""
    if SERVICE_NAME.match(settings["pam"]["service"]):
        return []
    return ["PAM: the service must be a plain file name"]


def check_ldap(settings: Settings) -> list[str]:
    """Return problems with the LDAP section."""
    ldap = settings["ldap"]
    if not ldap["enabled"]:
        return []

    problems = []
    scheme   = urllib.parse.urlsplit(ldap["url"]).scheme
    if scheme not in ("ldap", "ldaps"):
        problems.append("LDAP: the server must start with ldaps:// or ldap://")
    elif scheme == "ldap" and not ldap["start_tls"] and not is_loopback_url(ldap["url"]):
        problems.append("LDAP: ldap:// needs StartTLS, or passwords would be sent unencrypted")
    if "{username}" not in ldap["user_filter"]:
        problems.append("LDAP: the user filter must contain {username}")
    if not ldap["user_base"]:
        problems.append("LDAP: the user base DN is required")
    return problems


def check_oidc(settings: Settings) -> list[str]:
    """Return problems with the OpenID Connect section."""
    oidc = settings["oidc"]
    if not oidc["enabled"]:
        return []

    problems = []
    if not is_safe_url(oidc["issuer"]):
        problems.append("OpenID Connect: the issuer must start with https://")
    if not oidc["client_id"]:
        problems.append("OpenID Connect: the client ID is required")
    if "openid" not in oidc["scopes"].split():
        problems.append("OpenID Connect: the scopes must include openid")
    if not settings["https"]["public_url"]:
        problems.append("OpenID Connect: the public address (under HTTPS) is required")
    return problems


def check_smtp(settings: Settings) -> list[str]:
    """Email needs a server and a sender, and is unencrypted only to this machine."""
    smtp = settings["smtp"]
    if not smtp["enabled"]:
        return []
    problems = []
    if not smtp["host"]:
        problems.append("Email needs a server.")
    if not smtp["sender"]:
        problems.append("Email needs a From address.")
    if smtp["security"] == "none" and smtp["host"] and not is_loopback_url(f"smtp://{smtp['host']}"):
        problems.append("Unencrypted email is only allowed to a server on this machine.")
    if smtp["security"] == "none" and smtp["username"]:
        problems.append("A password is never sent unencrypted; choose STARTTLS or TLS.")
    return problems


def validate(settings: Settings) -> None:
    """Raise InvalidSettings when settings are unusable or would be unsafe."""
    problems = [*check_access(settings), *check_https(settings),
                *check_pam(settings), *check_ldap(settings), *check_oidc(settings),
                *check_smtp(settings)]
    if problems:
        raise InvalidSettings(problems)


def tls_context(settings: Settings, folder: Path | None = None) -> ssl.SSLContext | None:
    """Return the TLS configuration for the built-in HTTPS server: the certificate set, or else
    (given the configuration ``folder``) a self-signed one, made the first time; None for plain
    HTTP (behind a proxy that terminates HTTPS)."""
    https = settings["https"]
    if https["certificate"]:
        certificate, key = https["certificate"], https["key"]
    elif https["self_signed"] and folder is not None:
        certificate, key = (str(path) for path in self_signed(folder))
    else:
        return None
    context                 = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(certificate, key)
    return context


# =============================================================================
# Core Logic
# =============================================================================

# For each section with a secret, the setting that says where the secret is sent.
SECRET_PLACES = {"ldap": "url", "oidc": "issuer", "smtp": "host"}


def merged(current: Settings, update: Any) -> Settings:
    """Return current settings with an update applied.

    A secret that is missing, null, or true/false keeps its stored value, because the page
    never receives secrets to send back, only whether each is set. An empty string clears it.
    """
    if not isinstance(update, dict):
        raise InvalidSettings(["Settings must be an object"])

    result   = copy.deepcopy(current)
    problems = []
    # A secret is kept only while it goes to the same place: when a section's server changes,
    # its stored secret is dropped unless a new one comes with the change, so nobody can send
    # the old one to a server of their choosing.
    for section, address in SECRET_PLACES.items():
        given = update.get(section)
        values: dict[str, Any] = given if isinstance(given, dict) else {}
        moved = address in values and values[address] != current[section][address]
        for name, spec in FIELDS[section].items():
            if spec.secret and moved and not (isinstance(values.get(name), str) and values[name]):
                result[section][name] = ""
    for section, values in update.items():
        if section not in FIELDS or not isinstance(values, dict):
            problems.append(f"Unknown section {section!r}")
            continue
        for name, value in values.items():
            field = FIELDS[section].get(name)
            if field is None:
                problems.append(f"{SECTIONS[section]}: unknown setting {name!r}")
                continue
            # A secret comes back as null, or as the true/false "is it set" the page was given;
            # either keeps what is stored.
            if field.secret and (value is None or isinstance(value, bool)):
                continue
            problem = check_value(field, value)
            if problem:
                problems.append(f"{SECTIONS[section]}: {field.label} {problem}")
            else:
                result[section][name] = value
    if problems:
        raise InvalidSettings(problems)
    return result


def without_secrets(settings: Settings) -> Settings:
    """Return settings with each secret replaced by whether it is set."""
    return {section: {name: bool(value) if FIELDS[section][name].secret else value
                      for name, value in values.items()}
            for section, values in settings.items()}


def schema() -> list[dict[str, Any]]:
    """Describe every field so the settings page can draw itself."""
    return [{
        "id"    : section,
        "title" : SECTIONS[section],
        "fields": [{
            "id"     : name,
            "label"  : field.label,
            "help"   : field.help,
            "default": None if field.secret else field.default,
            "kind"   : "secret" if field.secret else type(field.default).__name__,
            "choices": field.choices,
            "limits" : field.limits,
        } for name, field in fields.items()],
    } for section, fields in FIELDS.items()]


class SettingsFile:
    """Settings on disk, readable only by the user running the server."""

    def __init__(self, folder: Path) -> None:
        self._path = folder / SETTINGS_FILE

    def load(self) -> Settings:
        """Return stored settings; a damaged file is an error, never an open door."""
        try:
            stored = json.loads(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return defaults()
        except ValueError as error:
            raise InvalidSettings([f"{self._path} is not valid JSON: {error}"]) from error
        return merged(defaults(), with_current_names(stored))

    def save(self, settings: Settings) -> None:
        """Replace the stored settings in one step."""
        self._path.parent.mkdir(mode=PRIVATE_DIR, parents=True, exist_ok=True)
        handle, temporary = tempfile.mkstemp(dir=self._path.parent, prefix=".settings.")
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(settings, stream, indent=2)
        os.chmod(temporary, PRIVATE_FILE)
        os.replace(temporary, self._path)
