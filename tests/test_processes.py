"""Helper commands run with a time limit: a command's messages can be followed as they come."""

# =============================================================================
# Imports
# =============================================================================

import subprocess

import pytest

from antsible.processes          import run_streaming
from antsible.running.listings   import too_long


# =============================================================================
# Tests
# =============================================================================

def test_messages_are_handed_over_line_by_line_and_output_is_kept() -> None:
    seen: list[str] = []
    done = run_streaming(["sh", "-c", "echo listing; echo first >&2; sleep 0.1; echo second >&2"],
                         10, seen.append)
    assert seen == ["first", "second"]
    assert (done.returncode, done.stdout, done.stderr) == (0, "listing\n", "first\nsecond\n")


def test_a_command_past_its_time_is_stopped() -> None:
    seen: list[str] = []
    with pytest.raises(subprocess.TimeoutExpired) as late:
        run_streaming(["sh", "-c", "echo started >&2; sleep 30"], 0.5, seen.append)
    assert seen == ["started"]
    # What it said goes with it, for saying why it was stopped.
    assert late.value.stderr == "started\n"


def test_a_stopped_command_is_said_with_its_last_words() -> None:
    late = subprocess.TimeoutExpired(["ansible-playbook"], 120, stderr="Reading mars\nWaiting\n")
    assert too_long(late) == ("Ansible did not answer within 120 seconds and was stopped. "
                              "What it said last: Reading mars | Waiting")
