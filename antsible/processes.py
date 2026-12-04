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
import threading

from collections.abc import Callable
from typing          import Any


# =============================================================================
# Constants
# =============================================================================

# How long, once a command has ended, to wait for the last of its output to be read.
READER_WAIT_S = 5


# =============================================================================
# Core Logic
# =============================================================================

def _end_group(process: subprocess.Popen[Any]) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(process.pid, signal.SIGKILL)


def run_streaming(command: list[str], timeout: float, on_line: Callable[[str], None],
                  **options: Any) -> subprocess.CompletedProcess[str]:
    """Like ``run_bounded`` with text output captured, but each line the command writes to
    stderr is also given to ``on_line`` as it comes, for showing a command's progress live."""
    # A list, never a shell: callers pass fixed programs and checked values.
    process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,  # noqa: S603
                               stderr=subprocess.PIPE, text=True, start_new_session=True,
                               **options)
    out: list[str] = []
    err: list[str] = []

    def read_out() -> None:
        out.append(process.stdout.read() if process.stdout else "")

    def read_err() -> None:
        for line in process.stderr or ():
            err.append(line)
            on_line(line.rstrip("\n"))

    readers = [threading.Thread(target=read_out, daemon=True),
               threading.Thread(target=read_err, daemon=True)]
    for reader in readers:
        reader.start()
    try:
        process.wait(timeout=timeout)
    except subprocess.TimeoutExpired as late:
        _end_group(process)
        process.wait()
        for reader in readers:
            reader.join(READER_WAIT_S)
        # What it said before it was stopped goes with the exception, for saying why.
        # Text, as subprocess gives it for a text-mode command; typeshed says bytes only.
        late.stdout = "".join(out)  # type: ignore[assignment]
        late.stderr = "".join(err)  # type: ignore[assignment]
        raise
    finally:
        _end_group(process)
        for reader in readers:
            reader.join(READER_WAIT_S)
    return subprocess.CompletedProcess(command, process.returncode, "".join(out), "".join(err))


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
    except subprocess.TimeoutExpired as late:
        _end_group(process)
        # What it said before it was stopped goes with the exception, for saying why.
        late.stdout, late.stderr = process.communicate()
        raise
    finally:
        _end_group(process)
    if check and process.returncode:
        raise subprocess.CalledProcessError(process.returncode, command, out, err)
    return subprocess.CompletedProcess(command, process.returncode, out, err)
