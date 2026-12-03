"""How often one person may do something costly or sensitive: launch runs, or write to the
vault. A sliding window per person and organization; beyond it the request is refused with
429 until the window has room again. Kept in memory: a restart forgets it."""

# =============================================================================
# Imports
# =============================================================================

import threading
import time

from collections     import deque
from collections.abc import Callable


# =============================================================================
# Constants
# =============================================================================

# Who is remembered at most, so a flood of names cannot grow the table without end.
MAX_KEYS = 10_000


# =============================================================================
# Core Logic
# =============================================================================

class RateLimit:
    """At most ``count`` requests per key in any ``window`` seconds."""

    def __init__(self, count: int, window: float,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.count  = count
        self.window = window
        self._clock = clock
        self._lock  = threading.Lock()
        self._seen: dict[str, deque[float]] = {}

    def allow(self, key: str) -> bool:
        """Count one request for ``key``; False (and not counted) when it is over the limit."""
        now = self._clock()
        with self._lock:
            times = self._seen.setdefault(key, deque())
            while times and now - times[0] >= self.window:
                times.popleft()
            if len(times) >= self.count:
                return False
            times.append(now)
            if len(self._seen) > MAX_KEYS:
                for name in [name for name, kept in self._seen.items()
                             if not kept or now - kept[-1] >= self.window]:
                    del self._seen[name]
            return True


__all__ = ["RateLimit"]
