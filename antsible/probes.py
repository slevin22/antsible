"""Guessing a secret by its mask. A masked value tells whoever chose it that it equals a secret,
so values a person supplies (a launch's limit, tags, variables and answers; an inventory's
files) are checked against the secrets they would be masked as. A hit is refused, as if the
value were wrong in some other way, and logged as a possible probe, with who and where but never
the value. A few in a day pause that person's launches and inventory changes until an
administrator of the organization lets them go on; refusals count the same, so asking again
and again is no way around it.

Guesses that miss cost no hits, so what a person types is also limited by how much they try:
each check spends the characters typed (at least MIN_TRY), from a budget per person and
organization that refills over an hour. A value is matched in every form the log would mask
(base64, URL and JSON escapes), not only as typed.
"""

# =============================================================================
# Imports
# =============================================================================

import json
import os
import threading
import time

from collections     import deque
from collections.abc import Iterable
from pathlib         import Path
from typing          import Any

from antsible.redaction import MIN_KNOWN_LENGTH, encoded_forms


# =============================================================================
# Constants
# =============================================================================

ORGS_FOLDER = "orgs"
PROBES_FILE = "probes.json"
PROBES_BEFORE_PAUSE = 3
WINDOW_S    = 24 * 3600
REFUSED     = ("These values cannot be used. If that is a surprise, ask the organization's "
               "administrators.")
PAUSED      = ("Your launches and inventory changes here are paused, after values that matched "
               "secrets. The organization's administrators can let them go on (People page).")
TOO_MANY    = ("You have tried a lot of values in the last hour. Wait a while, then try again.")
# Characters of typed values a person may have checked in an hour, and the least one check costs.
TRY_BUDGET  = 20_000
MIN_TRY     = 20
TRY_WINDOW_S = 3600


# =============================================================================
# Helpers
# =============================================================================

def strings_in(value: Any) -> Iterable[str]:
    """Every text in a value, however deep."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for name, item in value.items():
            yield str(name)
            yield from strings_in(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from strings_in(item)


def matches_secret(values: Any, secrets: Iterable[str]) -> bool:
    """Whether a secret appears in any of the values: the log would mask it there, which tells
    whoever chose the value that they guessed it."""
    known = {form.lower() for secret in secrets if len(secret.strip()) >= MIN_KNOWN_LENGTH
             for form in encoded_forms(secret) if len(form) >= MIN_KNOWN_LENGTH}
    return any(form in text.lower() for text in strings_in(values) for form in known)


# =============================================================================
# Core logic
# =============================================================================

class ProbeGuard:
    """Counts possible probes per person in each organization, and who is paused."""

    def __init__(self, state_dir: Path, activity: Any, clock: Any = time.time) -> None:
        self._root     = state_dir / ORGS_FOLDER
        self._activity = activity
        self._clock    = clock
        self._lock     = threading.Lock()
        # What each person has tried lately, as (when, characters), per organization.
        self._tries: dict[tuple[str, str], deque[tuple[float, int]]] = {}

    def spend(self, organization: str, person: str, given: Any) -> bool:
        """Count a check of typed values against the person's hourly budget. False, counting
        nothing, when it would go over."""
        cost = max(MIN_TRY, sum(len(text) for text in strings_in(given)))
        now  = self._clock()
        with self._lock:
            tries = self._tries.setdefault((organization, person), deque())
            while tries and now - tries[0][0] >= TRY_WINDOW_S:
                tries.popleft()
            if sum(spent for _, spent in tries) + cost > TRY_BUDGET:
                return False
            tries.append((now, cost))
            return True

    def _read(self, organization: str) -> dict[str, dict[str, Any]]:
        try:
            found = json.loads((self._root / organization / PROBES_FILE).read_text())
        except (OSError, ValueError):
            return {}
        return found if isinstance(found, dict) else {}

    def _write(self, organization: str, state: dict[str, dict[str, Any]]) -> None:
        folder = self._root / organization
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        temporary = folder / f"{PROBES_FILE}.tmp"
        temporary.write_text(json.dumps(state))
        os.chmod(temporary, 0o600)
        os.replace(temporary, folder / PROBES_FILE)

    def is_paused(self, organization: str, person: str) -> bool:
        """Whether a person's launches and inventory changes wait for an administrator."""
        return bool(self._read(organization).get(person, {}).get("paused"))

    def paused(self, organization: str) -> list[dict[str, Any]]:
        """Who is paused, for the People page."""
        return [{"person": person, "since": entry.get("paused_at"), "probes": len(entry["times"])}
                for person, entry in sorted(self._read(organization).items())
                if entry.get("paused")]

    def record(self, organization: str, person: str, where: str) -> bool:
        """Note a possible probe. True when it pauses the person."""
        now = self._clock()
        with self._lock:
            state = self._read(organization)
            entry = state.setdefault(person, {"times": [], "paused": False})
            entry["times"] = [*(moment for moment in entry["times"] if now - moment < WINDOW_S),
                              now]
            pausing = not entry["paused"] and len(entry["times"]) >= PROBES_BEFORE_PAUSE
            if pausing:
                entry.update(paused=True, paused_at=now)
            self._write(organization, state)
        self._activity.record(organization, person, "secret.probe", outcome="problems",
                              thing=where, detail="a value matched a secret it would be "
                              "masked as" + ("; launches and inventory changes paused"
                                              if pausing else ""))
        return pausing

    def release(self, organization: str, person: str, by: str) -> bool:
        """Let a paused person go on; their count starts again."""
        with self._lock:
            state = self._read(organization)
            if not state.get(person, {}).get("paused"):
                return False
            state[person] = {"times": [], "paused": False}
            self._write(organization, state)
        self._activity.record(organization, by, "secret.release", thing=f"person:{person}")
        return True


__all__ = ["PAUSED", "REFUSED", "TOO_MANY", "ProbeGuard", "matches_secret"]
