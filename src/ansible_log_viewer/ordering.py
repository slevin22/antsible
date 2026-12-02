"""Work out playbook order from the order in which each host met its tasks.

Every host runs its own tasks in playbook order, so each host's sequence is a partial view
of the whole. Combining those views gives the order a normal linear run would have shown.
"""

# =============================================================================
# Imports
# =============================================================================

import re

from collections.abc import Iterable


# =============================================================================
# Constants
# =============================================================================

LOCATION = re.compile(r"^(?P<file>.*):(?P<line>\d+)$")


# =============================================================================
# Helpers
# =============================================================================

def split_location(path: str) -> tuple[str, int]:
    """Split ``file.yml:12`` into its file and line."""
    match = LOCATION.match(path)
    return (match["file"], int(match["line"])) if match else (path, 0)


def choose_next(ready: list[str], locations: dict[str, str]) -> str:
    """Pick the next task among those with nothing left before them.

    The earliest seen wins, unless a task higher up in the same file is also ready. That is
    how a rescue section lands after the block tasks other hosts are still running.
    """
    first             = ready[0]
    file_name, lowest = split_location(locations[first])
    chosen            = first

    for task in ready[1:]:
        other_file, line = split_location(locations[task])
        if other_file == file_name and line < lowest:
            chosen, lowest = task, line
    return chosen


# =============================================================================
# Core Logic
# =============================================================================

class TaskOrder:
    """An ordering of tasks that never contradicts what any host was seen doing."""

    def __init__(self) -> None:
        self._after     : dict[str, set[str]] = {}
        self._locations : dict[str, str]      = {}

    def add(self, task: str, location: str) -> None:
        """Register a task; insertion order records when it was first seen."""
        self._after.setdefault(task, set())
        self._locations.setdefault(task, location)

    def would_contradict(self, earlier: str, later: str) -> bool:
        """Return whether placing ``earlier`` before ``later`` conflicts with known order."""
        pending = [later]
        visited = set()
        while pending:
            task = pending.pop()
            if task == earlier:
                return True
            if task not in visited:
                visited.add(task)
                pending.extend(self._after[task])
        return False

    def connect(self, earlier: str, later: str) -> bool:
        """Record that one task ran before another; return whether that was news."""
        if later in self._after[earlier]:
            return False
        self._after[earlier].add(later)
        return True

    def sorted(self) -> list[str]:
        """Return every task in playbook order."""
        waiting = self._count_predecessors(self._after.values())
        ready   = [task for task in self._after if waiting[task] == 0]
        seen    = {task: position for position, task in enumerate(self._after)}
        ordered = []

        while ready:
            task = choose_next(ready, self._locations)
            ready.remove(task)
            ordered.append(task)

            for later in self._after[task]:
                waiting[later] -= 1
                if waiting[later] == 0:
                    ready.append(later)
            ready.sort(key=seen.__getitem__)
        return ordered

    def _count_predecessors(self, successors: Iterable[set[str]]) -> dict[str, int]:
        counts = dict.fromkeys(self._after, 0)
        for tasks in successors:
            for task in tasks:
                counts[task] += 1
        return counts
