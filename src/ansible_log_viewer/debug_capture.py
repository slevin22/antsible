"""Record -vvv level messages without making the terminal verbose.

Ansible drops verbose messages before any callback can see them. Wrapping the method that
makes that decision lets each message be recorded and then handled exactly as usual.
"""

# =============================================================================
# Imports
# =============================================================================

import multiprocessing

from collections.abc import Callable
from typing          import Any


# =============================================================================
# Constants
# =============================================================================

# Display.vvv() uses caplevel 2. Levels above it are connection internals (-vvvv and up).
HIGHEST_CAPLEVEL = 2


# =============================================================================
# Helpers
# =============================================================================

def is_no_log(task: Any) -> bool:
    """Return whether a task hides its output.

    An unevaluated template counts as hidden, since its outcome is not known here.
    """
    return getattr(task, "no_log", None) not in (None, False)


def current_worker() -> tuple[str, Any] | None:
    """Return the host name and task this worker process is running, if it is a worker."""
    process = multiprocessing.current_process()
    host    = getattr(process, "_host", None)
    task    = getattr(process, "_task", None)
    if host is None or task is None:
        return None
    return host.get_name(), task


# =============================================================================
# Core Logic
# =============================================================================

def install(display_class: Any, record: Callable[[str, str, str], None]) -> None:
    """Wrap ``Display.verbose`` so worker messages are also passed to ``record``.

    ``record`` receives the host name, task UUID, and message. Messages from tasks that use
    no_log are never recorded. Recording problems must not affect the playbook.
    """
    original = display_class.verbose

    def verbose(self: Any, msg: Any, host: Any = None, caplevel: int = 2, **extra: Any) -> Any:
        worker = current_worker()
        if worker is not None and caplevel <= HIGHEST_CAPLEVEL:
            host_name, task = worker
            if not is_no_log(task):
                try:
                    record(host_name, task._uuid, str(msg))
                except OSError:
                    pass
        return original(self, msg, host=host, caplevel=caplevel, **extra)

    display_class.verbose = verbose
