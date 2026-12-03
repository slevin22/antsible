"""Runs start first come, first served, a few at once; a waiting run can be taken out or moved
forward, and an organization's administrator never moves another organization's runs back."""

import threading
import time

from antsible.running.queue import RunQueue


def until(condition, seconds: float = 5) -> None:
    """Wait for a state, not for a guess at how long it takes; fail loudly if it never comes."""
    deadline = time.monotonic() + seconds
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError("the queue never got there")
        time.sleep(0.005)


def test_runs_start_in_order_and_only_as_many_as_there_are_slots() -> None:
    queue   = RunQueue(1)
    started: list[str] = []

    def run(name: str) -> None:
        if queue.wait_turn(name, "web"):
            started.append(name)

    assert queue.wait_turn("first", "web")
    threads = [threading.Thread(target=run, args=(name,)) for name in ("second", "third")]
    for count, thread in enumerate(threads, 1):
        thread.start()
        until(lambda count=count: len(queue.waiting()) == count)
    assert [item.run_id for item in queue.waiting()] == ["second", "third"]
    assert queue.running() == 1
    queue.done()
    until(lambda: started == ["second"])
    queue.done()
    for thread in threads:
        thread.join(timeout=2)
    assert started == ["second", "third"]


def test_a_waiting_run_can_be_taken_out() -> None:
    queue = RunQueue(1)
    assert queue.wait_turn("first", "web")
    outcome: list[bool] = []
    thread = threading.Thread(target=lambda: outcome.append(queue.wait_turn("second", "web")))
    thread.start()
    until(lambda: len(queue.waiting()) == 1)
    assert queue.take_out("second")
    thread.join(timeout=2)
    assert outcome == [False] and not queue.take_out("second")


def test_moving_forward_within_an_organization_moves_no_one_else_back() -> None:
    queue = RunQueue(0)
    for count, (run_id, organization) in enumerate((("a1", "a"), ("b1", "b"), ("a2", "a"),
                                                    ("b2", "b")), 1):
        threading.Thread(target=queue.wait_turn, args=(run_id, organization), daemon=True).start()
        until(lambda count=count: len(queue.waiting()) == count)
    assert queue.move_first("a2", within="a")
    assert [item.run_id for item in queue.waiting()] == ["a2", "b1", "a1", "b2"]
    assert [(item.run_id, item.place) for item in queue.waiting("b")] == [("b1", 2), ("b2", 4)]
    assert queue.move_first("b2")
    assert queue.waiting()[0].run_id == "b2"
    for run_id in ("a1", "a2", "b1", "b2"):
        queue.take_out(run_id)
