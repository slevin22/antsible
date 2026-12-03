"""API tokens: a person's way to call Antsible from scripts. Each belongs to one person and one
organization, carries a level no higher than theirs there (optionally only for named
templates), and expires. Only a hash of the secret is kept; the secret is shown once.

A token speaks for its person as they are now: if the access rules stop letting them in, or
their local account is switched off or deleted, their tokens stop working too, and they are
removed when the person is signed out everywhere or given a new password by an administrator or
a reset link. A token never acts through a group: groups come from the sign-in, which a script
does not do, so they cannot be asked again. A token is never a server administrator, and never
signs in.
"""

# =============================================================================
# Imports
# =============================================================================

import hashlib
import json
import os
import re
import secrets
import threading
import time

from collections.abc import Callable
from dataclasses     import asdict, dataclass, field
from pathlib         import Path
from typing          import Any

from antsible.auth.identity import Identity, TokenScope


# =============================================================================
# Constants
# =============================================================================

TOKENS_FILE  = "tokens.json"
PREFIX       = "ant_"
SECRET       = re.compile(r"^ant_[A-Za-z0-9_-]{20,100}$")
MAX_DAYS     = 365
MAX_PER_PERSON = 50
# Last use is written at most this often, so a busy script does not rewrite the file each time.
TOUCH_EVERY_S = 60


# =============================================================================
# Types
# =============================================================================

@dataclass
class Token:
    """One token as kept: never its secret, only the secret's hash."""

    id          : str
    hash        : str
    method      : str
    username    : str
    groups      : list[str]
    name        : str
    organization: str
    level       : str
    templates   : list[str] = field(default_factory=list)
    created     : float     = 0.0
    expires     : float     = 0.0
    last_used   : float     = 0.0

    def view(self) -> dict[str, Any]:
        """What the person sees of it."""
        return {"id": self.id, "name": self.name, "organization": self.organization,
                "level": self.level, "templates": self.templates, "created": self.created,
                "expires": self.expires, "last_used": self.last_used or None,
                "owner": f"{self.method}:{self.username}"}


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


# =============================================================================
# Core logic
# =============================================================================

class TokenStore:
    """Every API token, in one private file."""

    def __init__(self, state_dir: Path, clock: Any = time.time) -> None:
        self._path  = state_dir / TOKENS_FILE
        self._lock  = threading.Lock()
        self._clock = clock
        # Whether a person may still use a token (their account is there and switched on, and
        # the access rules let them in); set by the sign-in service.
        self.holder_ok: Callable[[Identity], bool] = lambda _identity: True
        self._tokens: dict[str, Token] = {}
        try:
            for item in json.loads(self._path.read_text(encoding="utf-8")):
                token = Token(**item)
                self._tokens[token.id] = token
        except (OSError, ValueError, TypeError):
            self._tokens = {}

    def _save(self) -> None:
        self._path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        temporary = self._path.with_suffix(".tmp")
        handle = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            json.dump([asdict(token) for token in self._tokens.values()], file)
        os.replace(temporary, self._path)

    def of(self, identity: Identity) -> list[Token]:
        """A person's tokens, newest first."""
        with self._lock:
            return sorted((token for token in self._tokens.values()
                           if (token.method, token.username) == (identity.method,
                                                                  identity.username)),
                          key=lambda token: token.created, reverse=True)

    def every(self) -> list[Token]:
        """Every token, for server administrators."""
        with self._lock:
            return sorted(self._tokens.values(), key=lambda token: token.created, reverse=True)

    def create(self, identity: Identity, name: str, organization: str, level: str,
               templates: list[str], days: int) -> tuple[Token, str]:
        """A new token and its secret, which is never kept."""
        secret = PREFIX + secrets.token_urlsafe(32)
        now    = self._clock()
        token  = Token(id=secrets.token_hex(6), hash=_hash(secret), method=identity.method,
                       username=identity.username, groups=[], name=name,
                       organization=organization, level=level, templates=list(templates),
                       created=now, expires=now + days * 86400)
        with self._lock:
            if len(self.of_unlocked(identity)) >= MAX_PER_PERSON:
                raise ValueError(f"A person may have at most {MAX_PER_PERSON} tokens.")
            self._tokens[token.id] = token
            self._save()
        return token, secret

    def of_unlocked(self, identity: Identity) -> list[Token]:
        return [token for token in self._tokens.values()
                if (token.method, token.username) == (identity.method, identity.username)]

    def revoke_of(self, identity: Identity) -> list[Token]:
        """Remove every token of a person; those removed."""
        with self._lock:
            gone = self.of_unlocked(identity)
            for token in gone:
                del self._tokens[token.id]
            if gone:
                self._save()
            return gone

    def revoke(self, token_id: str) -> Token | None:
        """Remove a token; the one removed, or None."""
        with self._lock:
            token = self._tokens.pop(token_id, None)
            if token is not None:
                self._save()
            return token

    def identify(self, secret: str | None) -> Identity | None:
        """Who a bearer secret speaks for, scoped by its token; None for an unknown, malformed
        or expired one."""
        if not secret or not SECRET.match(secret):
            return None
        wanted = _hash(secret)
        now    = self._clock()
        with self._lock:
            token = next((token for token in self._tokens.values()
                          if secrets.compare_digest(token.hash, wanted)), None)
            if token is None or token.expires <= now:
                return None
        # Asked outside the lock: it reads the accounts and settings.
        if not self.holder_ok(Identity(token.method, token.username)):
            return None
        with self._lock:
            if token.id in self._tokens and now - token.last_used >= TOUCH_EVERY_S:
                token.last_used = now
                self._save()
        return Identity(token.method, token.username, frozenset(),
                        TokenScope(token.id, token.name, token.organization, token.level,
                                   tuple(token.templates)))


__all__ = ["MAX_DAYS", "Token", "TokenStore"]
