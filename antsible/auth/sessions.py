"""Signed-in sessions and limits on sign-in attempts. Both live only in memory."""

# =============================================================================
# Imports
# =============================================================================

import hashlib
import secrets
import threading
import time

from collections import OrderedDict, deque
from dataclasses import dataclass
from typing      import Any

from antsible.auth.identity import Identity


# =============================================================================
# Constants
# =============================================================================

TOKEN_BYTES    = 32
MAX_SESSIONS   = 5000
MAX_TRACKED    = 10000
WINDOW_SECONDS = 300
MAX_FAILURES   = 10


# =============================================================================
# Helpers
# =============================================================================

def digest(token: str) -> str:
    """Return what is stored for a token, so that memory never holds a usable one."""
    return hashlib.sha256(token.encode("utf-8", "replace")).hexdigest()


# =============================================================================
# Core Logic
# =============================================================================

@dataclass
class Session:
    """One signed-in browser. ``idle`` is how long it may go unused (0 for no limit), and
    ``used`` when it was last used."""

    identity: Identity
    expires : float
    started : float
    idle    : float = 0.0
    used    : float = 0.0


class SessionStore:
    """Issues and looks up session tokens."""

    def __init__(self) -> None:
        self._lock     = threading.Lock()
        self._sessions : OrderedDict[str, Session] = OrderedDict()

    def create(self, identity: Identity, seconds: float, idle: float = 0.0) -> str:
        """Start a session lasting ``seconds``, ending sooner when unused for ``idle`` seconds
        (0 for no such limit), and return its token."""
        token = secrets.token_urlsafe(TOKEN_BYTES)
        with self._lock:
            now = time.monotonic()
            self._sessions[digest(token)] = Session(identity, now + seconds, now, idle, now)
            while len(self._sessions) > MAX_SESSIONS:
                self._sessions.popitem(last=False)
        return token

    def find(self, token: str) -> Identity | None:
        """Return who a token belongs to, unless it is unknown or has expired."""
        with self._lock:
            session = self._sessions.get(digest(token))
            if session is None:
                return None
            now = time.monotonic()
            if session.expires < now or (session.idle and now - session.used > session.idle):
                del self._sessions[digest(token)]
                return None
            session.used = now
            return session.identity

    def age(self, token: str) -> float | None:
        """Seconds since a live session's sign-in, or ``None`` when there is no such session."""
        if self.find(token) is None:
            return None
        with self._lock:
            session = self._sessions.get(digest(token))
            return time.monotonic() - session.started if session is not None else None

    def end(self, token: str) -> None:
        """End a session."""
        with self._lock:
            self._sessions.pop(digest(token), None)

    def end_for(self, identity: Identity, keep: str | None = None) -> int:
        """End every session of one person, but for ``keep`` (the one making the change).
        Returns how many ended."""
        kept = digest(keep) if keep else None
        with self._lock:
            ending = [key for key, session in self._sessions.items()
                      if session.identity.method == identity.method
                      and session.identity.username == identity.username and key != kept]
            for key in ending:
                del self._sessions[key]
        return len(ending)


    def signed_in(self) -> list[dict[str, Any]]:
        """Who is signed in now: each person once, with how many browsers and the newest
        sign-in's age in seconds. Never a token."""
        now = time.monotonic()
        found: dict[tuple[str, str], dict[str, Any]] = {}
        with self._lock:
            for session in self._sessions.values():
                if session.expires < now or (session.idle and now - session.used > session.idle):
                    continue
                key  = (session.identity.method, session.identity.username)
                seen = found.setdefault(key, {"method": key[0], "username": key[1],
                                              "browsers": 0, "seconds": now - session.started})
                seen["browsers"] += 1
                seen["seconds"]   = min(seen["seconds"], now - session.started)
        return sorted(found.values(), key=lambda item: (item["method"], item["username"]))


class AttemptLimiter:
    """Slows password guessing by counting recent attempts per client and per account.

    Every attempt is counted before the password is checked, so that many sent at once
    cannot all pass; a successful sign-in gives its attempt back.
    """

    def __init__(self) -> None:
        self._lock     = threading.Lock()
        self._attempts : OrderedDict[str, deque[float]] = OrderedDict()

    def begin(self, *keys: str) -> bool:
        """Count an attempt, or return False when one of the keys has had too many.

        A refused attempt counts nowhere and makes no entry, so floods of refused attempts
        cannot push out the counts of the accounts they target. When the table is full only
        spent entries make way; if none are spent, the attempt is refused.
        """
        now = time.monotonic()
        with self._lock:
            if any(len(self._recent(key, now)) >= MAX_FAILURES for key in keys):
                return False
            missing = [key for key in keys if key not in self._attempts]
            if missing and not self._room(len(missing), now):
                return False
            for key in keys:
                self._attempts.setdefault(key, deque()).append(now)
                self._attempts.move_to_end(key)
        return True

    def succeeded(self, *keys: str) -> None:
        """Give back the attempt that turned out to be a real sign-in."""
        with self._lock:
            for key in keys:
                if self._attempts.get(key):
                    self._attempts[key].pop()

    def _recent(self, key: str, now: float) -> deque[float]:
        """A key's attempts in the window, without making an entry for it."""
        times = self._attempts.get(key)
        if times is None:
            return deque()
        while times and times[0] < now - WINDOW_SECONDS:
            times.popleft()
        return times

    def _room(self, needed: int, now: float) -> bool:
        """Make room for new entries by dropping spent ones, oldest first."""
        if len(self._attempts) + needed <= MAX_TRACKED:
            return True
        for key in list(self._attempts):
            if not self._recent(key, now):
                del self._attempts[key]
                if len(self._attempts) + needed <= MAX_TRACKED:
                    return True
        return False
