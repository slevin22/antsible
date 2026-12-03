"""A secret handed over through a named pipe is read once and gone; nothing is left on disk."""

import threading
import time

from pathlib import Path

from ansible_log_viewer.handoff import one_time_file


def test_the_first_reader_gets_it_and_then_it_is_gone(tmp_path: Path) -> None:
    done = threading.Event()
    path = one_time_file(tmp_path / "vault-password", b"hunter2-long", done)
    assert path.is_fifo()
    assert path.read_bytes() == b"hunter2-long"
    for _ in range(50):
        if not path.exists():
            break
        time.sleep(0.02)
    assert not path.exists()


def test_it_gives_up_when_the_run_ends_unread(tmp_path: Path) -> None:
    done = threading.Event()
    path = one_time_file(tmp_path / "vault-password", b"hunter2-long", done, seconds=30)
    done.set()
    for _ in range(100):
        if not path.exists():
            break
        time.sleep(0.02)
    assert not path.exists()


def test_a_timed_out_command_takes_what_it_started_with_it(tmp_path: Path) -> None:
    import subprocess

    import pytest

    from ansible_log_viewer.processes import run_bounded
    marker = tmp_path / "child-still-running"
    script = f"sleep 3 && touch {marker} & sleep 30"
    with pytest.raises(subprocess.TimeoutExpired):
        run_bounded(["sh", "-c", script], timeout=0.5)
    time.sleep(3.5)
    assert not marker.exists()
