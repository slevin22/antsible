"""Local accounts: people who sign in with a username and password kept by Antsible itself.

Accounts live in the server's state folder (``auth/accounts.json``, readable by the server
alone), never in the config: password hashes do not belong in files that are edited, synced
or shared. Passwords are hashed with scrypt at OWASP's recommended cost (N=2^17, r=8, p=1),
each with its own random salt, and the cost is stored with each hash so it can be raised
later. Password rules follow NIST SP 800-63B: at least 15 characters, any characters, no
composition rules, and refused when common or built from the username.

Reset links carry a random token; only its SHA-256 is stored, it works once, and it expires
after 30 minutes. Temporary passwords an administrator sets must be changed at the next
sign-in.
"""

# =============================================================================
# Imports
# =============================================================================

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time

from dataclasses import asdict, dataclass, field, replace
from pathlib     import Path
from typing      import Any

from antsible.auth.identity import Identity, SignInFailed


# =============================================================================
# Constants
# =============================================================================

METHOD        = "local"
FOLDER        = "auth"
FILE_NAME     = "accounts.json"
USERNAME      = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
EMAIL         = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s]{1,63}$")
MIN_LENGTH    = 15
MAX_LENGTH    = 256
SCRYPT_N      = 2 ** 17
SCRYPT_R      = 8
SCRYPT_P      = 1
SALT_BYTES    = 16
HASH_BYTES    = 32
MAX_MEMORY    = 256 * 1024 * 1024
RESET_SECONDS = 30 * 60
TOKEN_BYTES   = 32
TEMPORARY_WORDS = 5

# A few of the most common passwords of 15 or more characters, refused outright.
COMMON = frozenset({
    "123456789012345", "1234567890123456", "passwordpassword", "qwertyuiopasdfg",
    "qwertyuiopasdfgh", "iloveyouiloveyou", "aaaaaaaaaaaaaaa", "abcdefghijklmno",
    "password1234567", "changemechangeme", "letmeinletmein1", "welcomewelcome1",
    "administrator123", "correcthorsebatterystaple",
})

# Words for temporary passwords: easy to read aloud, and long enough together.
WORDS = ("amber", "anchor", "aspen", "basil", "beacon", "birch", "canyon", "cedar", "clover",
         "comet", "coral", "delta", "ember", "falcon", "fern", "fjord", "garnet", "harbor",
         "hazel", "heron", "indigo", "island", "jasper", "juniper", "kestrel", "lagoon",
         "lantern", "maple", "meadow", "meteor", "nectar", "nimbus", "oak", "orbit", "otter",
         "pebble", "pine", "quartz", "quill", "raven", "ridge", "river", "saffron", "sierra",
         "spruce", "summit", "tide", "topaz", "tundra", "umber", "valley", "velvet", "willow",
         "winter", "yarrow", "zephyr")


# =============================================================================
# Types
# =============================================================================

class AccountProblem(Exception):
    """A change to an account was refused. The message is safe to show."""


@dataclass
class Account:
    """One local account. ``password`` is a scrypt hash, never the password."""

    username   : str
    name       : str  = ""
    email      : str  = ""
    password   : str  = ""
    must_change: bool = False
    disabled   : bool = False
    created    : str  = ""
    changed    : str  = ""
    resets     : dict[str, float] = field(default_factory=dict)

    def view(self) -> dict[str, Any]:
        """The account as admins see it: never its hash or reset tokens."""
        return {"username": self.username, "name": self.name, "email": self.email,
                "must_change": self.must_change, "disabled": self.disabled,
                "has_password": bool(self.password), "created": self.created,
                "changed": self.changed}


# =============================================================================
# Helpers
# =============================================================================

def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def hash_password(password: str) -> str:
    """A new scrypt hash of a password, as ``scrypt$n$r$p$salt$hash``."""
    salt = secrets.token_bytes(SALT_BYTES)
    found = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R,
                           p=SCRYPT_P, maxmem=MAX_MEMORY, dklen=HASH_BYTES)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_b64(salt)}${_b64(found)}"


def password_matches(password: str, stored: str) -> bool:
    """Whether a password matches a stored hash, compared in constant time."""
    try:
        kind, n, r, p, salt, wanted = stored.split("$")
        if kind != "scrypt":
            return False
        found = hashlib.scrypt(password.encode("utf-8"), salt=base64.b64decode(salt),
                               n=int(n), r=int(r), p=int(p), maxmem=MAX_MEMORY,
                               dklen=len(base64.b64decode(wanted)))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(found, base64.b64decode(wanted))


# A hash nobody's password matches, checked when a name is unknown so that a missing account
# takes as long to refuse as a wrong password.
_DUMMY = ""


def _dummy_hash() -> str:
    global _DUMMY  # made once, on first use, since hashing is slow
    if not _DUMMY:
        _DUMMY = hash_password(secrets.token_urlsafe(32))
    return _DUMMY


def password_problem(password: str, username: str) -> str | None:
    """Why a password may not be used, or ``None``."""
    if len(password) < MIN_LENGTH:
        return f"Use at least {MIN_LENGTH} characters. A few ordinary words together work well."
    if len(password) > MAX_LENGTH:
        return f"Use at most {MAX_LENGTH} characters."
    lowered = password.lower()
    if lowered in COMMON or len(set(lowered)) < 4:
        return "That password is too common or too repetitive."
    if username and username.lower() in lowered:
        return "A password may not contain the username."
    return None


def temporary_password() -> str:
    """A random password of several words, for an administrator to pass on."""
    return "-".join(secrets.choice(WORDS) for _ in range(TEMPORARY_WORDS)) \
        + f"-{secrets.randbelow(100):02d}"


def _token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


# =============================================================================
# Core Logic
# =============================================================================

class LocalAccounts:
    """Keeps local accounts and checks their passwords. Safe to use from several threads."""

    def __init__(self, state_dir: Path) -> None:
        self._file = state_dir / FOLDER / FILE_NAME
        self._lock = threading.Lock()
        # The parsed file and the (change time, size, inode) it was read at.
        self._cached: tuple[tuple[int, int, int], dict[str, Account]] | None = None

    # -- storage --------------------------------------------------------------

    def _load(self) -> dict[str, Account]:
        """The accounts, parsed again only when the file changed. Callers that change accounts
        hold the lock and save them; readers get copies they may change."""
        try:
            status = self._file.stat()
        except OSError:
            return {}
        key = (status.st_mtime_ns, status.st_size, status.st_ino)
        cached = self._cached
        if cached is not None and cached[0] == key:
            return {name: replace(account, resets=dict(account.resets))
                    for name, account in cached[1].items()}
        try:
            raw = json.loads(self._file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        accounts = {name: Account(**{key: value for key, value in item.items()
                                     if key in Account.__dataclass_fields__})
                    for name, item in raw.items() if isinstance(item, dict)}
        self._cached = (key, accounts)
        return {name: replace(account, resets=dict(account.resets))
                for name, account in accounts.items()}

    def _save(self, accounts: dict[str, Account]) -> None:
        self._file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        temporary = self._file.with_suffix(".tmp")
        with open(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w",
                  encoding="utf-8") as handle:
            json.dump({name: asdict(account) for name, account in accounts.items()}, handle)
        os.replace(temporary, self._file)
        self._cached = None  # a write inside the same time tick must not be missed

    # -- reading --------------------------------------------------------------

    def accounts(self) -> list[Account]:
        """Every account, by username."""
        return sorted(self._load().values(), key=lambda account: account.username)

    def get(self, username: str) -> Account | None:
        """One account."""
        return self._load().get(username)

    def must_change(self, username: str) -> bool:
        """Whether an account has to choose a new password before anything else."""
        account = self._load().get(username)
        return account is not None and account.must_change

    # -- signing in -----------------------------------------------------------

    def authenticate(self, _settings: Any, username: str, password: str) -> Identity:
        """Check a password; the same answer, and about the same time, for any failure."""
        name = username.strip().lower()
        account = self._load().get(name)
        stored = account.password if account is not None and account.password else _dummy_hash()
        matched = password_matches(password, stored)
        if account is None or not account.password or account.disabled or not matched:
            raise SignInFailed("local account refused")
        return Identity(METHOD, name)

    # -- changing -------------------------------------------------------------

    def save(self, username: str, name: str, email: str, disabled: bool) -> Account:
        """Make an account, or change one's name, email and whether it may sign in."""
        if not USERNAME.match(username):
            raise AccountProblem("A username is lowercase letters, digits, dots, dashes and _.")
        if email and not EMAIL.match(email):
            raise AccountProblem("That is not an email address.")
        if len(name) > 120 or "\n" in name:
            raise AccountProblem("A name is one line of up to 120 characters.")
        with self._lock:
            accounts = self._load()
            account = accounts.get(username) or Account(username, created=_now())
            account.name, account.email, account.disabled = name, email, disabled
            account.changed = _now()
            accounts[username] = account
            self._save(accounts)
            return account

    def delete(self, username: str) -> bool:
        """Remove an account. False when there was none."""
        with self._lock:
            accounts = self._load()
            if accounts.pop(username, None) is None:
                return False
            self._save(accounts)
            return True

    def set_password(self, username: str, password: str, must_change: bool) -> None:
        """Give an account a new password (checked against the rules)."""
        problem = password_problem(password, username)
        if problem:
            raise AccountProblem(problem)
        hashed = hash_password(password)
        with self._lock:
            accounts = self._load()
            account = accounts.get(username)
            if account is None:
                raise AccountProblem("There is no such account.")
            account.password, account.must_change = hashed, must_change
            account.resets, account.changed = {}, _now()
            self._save(accounts)

    def change_own(self, username: str, current: str, new: str) -> None:
        """A person's own change: the current password must match."""
        account = self.get(username)
        if account is None or not password_matches(current, account.password or _dummy_hash()):
            raise AccountProblem("The current password is not right.")
        if new == current:
            raise AccountProblem("Choose a password different from the current one.")
        self.set_password(username, new, must_change=False)

    def start_reset(self, username: str) -> str:
        """A single-use reset token for an account, valid for 30 minutes. Only its digest is
        kept."""
        token = secrets.token_urlsafe(TOKEN_BYTES)
        with self._lock:
            accounts = self._load()
            account = accounts.get(username)
            if account is None:
                raise AccountProblem("There is no such account.")
            now = time.time()
            account.resets = {digest: until for digest, until in account.resets.items()
                              if until > now}
            account.resets[_token_digest(token)] = now + RESET_SECONDS
            self._save(accounts)
        return token

    def finish_reset(self, token: str, password: str) -> str:
        """Set a new password with a reset token; returns the username. The token is spent,
        and only one request can spend it."""
        digest = _token_digest(token)
        expired = AccountProblem("This reset link has expired or was already used. "
                                 "Ask for a new one.")

        def holder(accounts: dict[str, Account]) -> Account | None:
            now = time.time()
            return next((account for account in accounts.values()
                         if account.resets.get(digest, 0) > now and not account.disabled), None)

        found = holder(self._load())
        if found is None:
            raise expired
        problem = password_problem(password, found.username)
        if problem:
            raise AccountProblem(problem)
        hashed = hash_password(password)
        with self._lock:
            accounts = self._load()
            account = holder(accounts)
            if account is None or account.username != found.username:
                raise expired
            account.password, account.must_change = hashed, False
            account.resets, account.changed = {}, _now()
            self._save(accounts)
        return account.username
