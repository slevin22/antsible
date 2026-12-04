"""Keep the loaded config current: reload when files change, keeping what last worked."""

# =============================================================================
# Imports
# =============================================================================

import logging
import os
import threading

from collections.abc import Callable
from pathlib         import Path

from antsible.config.loader import load_config
from antsible.config.model  import Config


# =============================================================================
# Constants
# =============================================================================

POLL_SECONDS = 2.0

LOGGER = logging.getLogger(__name__)


# =============================================================================
# Helpers
# =============================================================================

# Folders below the config root that hold no config: people's own preferences change often and
# never need the config reloaded.
NOT_CONFIG = frozenset({"preferences"})


def fingerprint(root: Path) -> tuple[tuple[str, int, int], ...]:
    """Name, size and change time of every config file below ``root``: cheap to compare."""
    found = []
    for folder, folders, names in os.walk(root):
        # Hidden folders and files (``.git`` above all) are never config, as the loader skips
        # them too; a save would otherwise show up a second time as Git writes.
        folders[:] = [name for name in folders if not name.startswith(".")
                      and not (Path(folder) == root and name in NOT_CONFIG)]
        for name in names:
            if name.startswith("."):
                continue
            path = Path(folder) / name
            try:
                status = path.stat()
            except OSError:
                continue
            found.append((str(path), status.st_size, status.st_mtime_ns))
    return tuple(sorted(found))


# =============================================================================
# Core Logic
# =============================================================================

class ConfigWatcher:
    """Holds the current config and reloads it in the background when files change."""

    def __init__(self, root: Path, on_change: Callable[[Config, Config | None], None] | None = None,
                 ) -> None:
        self.root       = root
        self._on_change = on_change
        self._lock      = threading.Lock()
        self._seen      = fingerprint(root)
        self._config    = load_config(root)
        self._stop      = threading.Event()
        self._listeners: list[Callable[[Config], None]] = []
        if on_change is not None:
            on_change(self._config, None)

    @property
    def config(self) -> Config:
        """The config in use now."""
        with self._lock:
            return self._config

    def check(self) -> bool:
        """Reload if any file changed. Return whether it did."""
        seen = fingerprint(self.root)
        if seen == self._seen:
            return False
        previous = self.config
        config   = load_config(self.root, previous)
        with self._lock:
            self._seen, self._config = seen, config
        LOGGER.info("Config reloaded: %d problem(s)", len(config.problems))
        if self._on_change is not None:
            self._on_change(config, previous)
        for listener in self._listeners:
            listener(config)
        return True

    def listen(self, listener: Callable[[Config], None]) -> None:
        """Call ``listener`` with the config now and after every reload, for parts of the
        server made after the watcher."""
        self._listeners.append(listener)
        listener(self.config)

    def start(self) -> None:
        """Check for changes every few seconds until ``stop``."""
        thread = threading.Thread(target=self._run, name="config-watcher", daemon=True)
        thread.start()

    def stop(self) -> None:
        """Stop checking."""
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.wait(POLL_SECONDS):
            try:
                self.check()
            except OSError:
                LOGGER.exception("Config could not be checked; keeping the current config")
