"""The order runs start in: first come, first served, at most ``slots`` at once.

A launch waits here until it is first in line and a slot is free. Its place can be read, it can
be taken out (cancelled), and an administrator can move it forward.
"""

# =============================================================================
# Imports
# =============================================================================

import threading

from dataclasses import dataclass


# =============================================================================
# Types
# =============================================================================

@dataclass(frozen=True)
class Waiting:
    """One queued run: its place (1 is next), and its organization."""

    run_id      : str
    organization: str
    place       : int


# =============================================================================
# Core Logic
# =============================================================================

class RunQueue:
    """Runs waiting for a slot, in order."""

    def __init__(self, slots: int) -> None:
        self.slots    = slots
        self._order   : list[tuple[str, str]] = []   # (run id, organization)
        self._active  = 0
        self._changed = threading.Condition()

    def wait_turn(self, run_id: str, organization: str) -> bool:
        """Queue a run and wait until it may start; False when it was taken out meanwhile."""
        with self._changed:
            self._order.append((run_id, organization))
            while True:
                if (run_id, organization) not in self._order:
                    return False
                if self._order[0][0] == run_id and self._active < self.slots:
                    self._order.pop(0)
                    self._active += 1
                    self._changed.notify_all()
                    return True
                self._changed.wait()

    def done(self) -> None:
        """A run that started has ended: its slot is free."""
        with self._changed:
            self._active -= 1
            self._changed.notify_all()

    def take_out(self, run_id: str) -> bool:
        """Take a waiting run out of the line. False when it was not waiting."""
        with self._changed:
            found = [entry for entry in self._order if entry[0] == run_id]
            for entry in found:
                self._order.remove(entry)
            self._changed.notify_all()
            return bool(found)

    def move_first(self, run_id: str, within: str | None = None) -> bool:
        """Move a waiting run forward: to the front of the line, or (``within`` an
        organization) to the first of the places that organization's runs hold, so no other
        organization's run moves back."""
        with self._changed:
            entry = next((item for item in self._order if item[0] == run_id), None)
            if entry is None:
                return False
            if within is None:
                self._order.remove(entry)
                self._order.insert(0, entry)
            else:
                places = [index for index, item in enumerate(self._order) if item[1] == within]
                ours   = [self._order[index] for index in places]
                ours.remove(entry)
                for index, item in zip(places, [entry, *ours], strict=True):
                    self._order[index] = item
            self._changed.notify_all()
            return True

    def waiting(self, organization: str | None = None) -> list[Waiting]:
        """The runs waiting, in order, with their places in the whole line."""
        with self._changed:
            return [Waiting(run_id, owner, index + 1)
                    for index, (run_id, owner) in enumerate(self._order)
                    if organization is None or owner == organization]

    def running(self) -> int:
        """How many runs are going now."""
        with self._changed:
            return self._active
