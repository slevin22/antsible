"""Running a helper command with a time limit that holds for everything it starts.

``subprocess.run(timeout=…)`` stops only the command itself; whatever it started (ssh under git,
pip under podman) keeps going. Here each command gets a process group of its own, and when the
time is up, or when it ends, the whole group goes.
"""

# =============================================================================
# Imports
# =============================================================================

import contextlib
import os
import signal
import subprocess

from typing import Any


# =============================================================================
# Core Logic
# =============================================================================

def _end_group(process: subprocess.Popen[Any]) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(process.pid, signal.SIGKILL)


def run_bounded(command: list[str], timeout: float, *, input: Any = None,
                capture_output: bool = False, text: bool = False, stdout: Any = None,
                stderr: Any = None, check: bool = False, **options: Any,
                ) -> subprocess.CompletedProcess[Any]:
    """Like ``subprocess.run``, but the command and everything it starts share a process group
    that is killed when the time is up (raising ``TimeoutExpired``) and when the command ends."""
    if capture_output:
        stdout = stderr = subprocess.PIPE
    # A list, never a shell: callers pass fixed programs and checked values.
    process = subprocess.Popen(command, stdin=subprocess.PIPE if input is not None  # noqa: S603
                               else subprocess.DEVNULL, stdout=stdout, stderr=stderr, text=text,
                               start_new_session=True, **options)
    try:
        out, err = process.communicate(input, timeout=timeout)
    except subprocess.TimeoutExpired:
        _end_group(process)
        process.communicate()
        raise
    finally:
        _end_group(process)
    if check and process.returncode:
        raise subprocess.CalledProcessError(process.returncode, command, out, err)
    return subprocess.CompletedProcess(command, process.returncode, out, err)
