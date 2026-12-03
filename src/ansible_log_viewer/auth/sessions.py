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

from ansible_log_viewer.auth.identity import Identity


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

@dataclass(frozen=True)
class Session:
    """One signed-in browser."""

    identity: Identity
    expires : float
    started : float


class SessionStore:
    """Issues and looks up session tokens."""

    def __init__(self) -> None:
        self._lock     = threading.Lock()
        self._sessions : OrderedDict[str, Session] = OrderedDict()

    def create(self, identity: Identity, seconds: float) -> str:
        """Start a session and return its token."""
        token = secrets.token_urlsafe(TOKEN_BYTES)
        with self._lock:
            now = time.monotonic()
            self._sessions[digest(token)] = Session(identity, now + seconds, now)
            while len(self._sessions) > MAX_SESSIONS:
                self._sessions.popitem(last=False)
        return token

    def find(self, token: str) -> Identity | None:
        """Return who a token belongs to, unless it is unknown or has expired."""
        with self._lock:
            session = self._sessions.get(digest(token))
            if session is None:
                return None
            if session.expires < time.monotonic():
                del self._sessions[digest(token)]
                return None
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


class AttemptLimiter:
    """Slows password guessing by counting recent attempts per client and per account.

    Every attempt is counted before the password is checked, so that many sent at once
    cannot all pass; a successful sign-in gives its attempt back.
    """

    def __init__(self) -> None:
        self._lock     = threading.Lock()
        self._attempts : OrderedDict[str, deque[float]] = OrderedDict()

    def begin(self, *keys: str) -> bool:
        """Count an attempt, or return False when one of the keys has had too many."""
        now = time.monotonic()
        with self._lock:
            recent = [self._recent(key, now) for key in keys]
            if any(len(times) >= MAX_FAILURES for times in recent):
                return False
            for times in recent:
                times.append(now)
        return True

    def succeeded(self, *keys: str) -> None:
        """Give back the attempt that turned out to be a real sign-in."""
        with self._lock:
            for key in keys:
                if self._attempts.get(key):
                    self._attempts[key].pop()

    def _recent(self, key: str, now: float) -> deque[float]:
        times = self._attempts.setdefault(key, deque())
        self._attempts.move_to_end(key)
        while times and times[0] < now - WINDOW_SECONDS:
            times.popleft()
        while len(self._attempts) > MAX_TRACKED:
            self._attempts.popitem(last=False)
        return times
