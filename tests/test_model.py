"""Task grouping, ordering, and log rendering from synthetic events."""

# =============================================================================
# Imports
# =============================================================================

from typing import Any

from ansible_log_viewer.log_writer import render
from ansible_log_viewer.model      import RunModel


# =============================================================================
# Helpers
# =============================================================================

class Script:
    """Builds a model by playing out events."""

    def __init__(self, *hosts: str) -> None:
        self.model = RunModel()
        self.time  = 0.0
        self.known: set[str] = set()
        self.send("play_start", uuid="p", name="play", hosts=list(hosts))

    def send(self, kind: str, **fields: Any) -> None:
        self.time += 1
        self.model.apply({"type": kind, "t": self.time, **fields})

    def start(self, host: str, name: str, line: int, uuid: str | None = None,
              handler: bool = False) -> str:
        uuid = uuid or f"{name}-uuid"
        if uuid not in self.known:
            self.known.add(uuid)
            self.send("task", uuid=uuid, name=name, action="command", path=f"site.yml:{line}",
                      chain=[], handler=handler)
        self.send("host_start", uuid=uuid, host=host)
        return uuid

    def run(self, host: str, *tasks: tuple[str, int], status: str = "ok",
            handler: bool = False) -> None:
        for name, line in tasks:
            uuid = self.start(host, name, line, handler=handler)
            self.send("host_result", uuid=uuid, host=host, status=status, result={})

    def order(self) -> list[str]:
        return [task.name for task in self.model.plays[0].ordered_tasks()]


# =============================================================================
# Tests
# =============================================================================

def test_a_late_host_joins_the_existing_heading() -> None:
    script = Script("a", "b")
    script.run("a", ("one", 1), ("two", 2), ("three", 3))
    script.run("b", ("one", 1))
    assert script.order() == ["one", "two", "three"]
    assert set(script.model.plays[0].ordered_tasks()[0].cells) == {"a", "b"}


def test_rescue_tasks_sort_after_the_block_even_when_they_arrive_first() -> None:
    script = Script("a", "b")
    script.run("b", ("first", 1), ("rescue", 9))
    script.run("a", ("first", 1), ("second", 2), ("after", 12))
    script.run("b", ("after", 12))
    assert script.order() == ["first", "second", "rescue", "after"]


def test_copies_of_an_included_task_share_a_heading() -> None:
    script = Script("a", "b")
    for host in ("a", "b"):
        uuid = script.start(host, "included", 4, uuid=f"copy-for-{host}")
        script.send("host_result", uuid=uuid, host=host, status="ok", result={})
    assert script.order() == ["included"]


def test_a_task_run_twice_by_one_host_gets_two_headings() -> None:
    script = Script("a")
    script.run("a", ("again", 1), ("again", 1))
    assert script.order() == ["again", "again"]


def test_handlers_flushed_at_different_points_stay_apart() -> None:
    script = Script("a", "b")
    script.run("a", ("one", 1))
    script.run("a", ("handler", 20), handler=True)
    script.run("a", ("two", 2))
    script.run("b", ("one", 1), ("two", 2))
    script.run("b", ("handler", 20), handler=True)
    assert script.order() == ["one", "handler", "two", "handler"]


def test_log_lists_hosts_in_inventory_order() -> None:
    script = Script("a", "b")
    script.run("b", ("one", 1))
    script.run("a", ("one", 1))
    text = render(script.model)
    assert text.index("ok: [a]") < text.index("ok: [b]")


def test_unfinished_work_is_marked_in_the_log() -> None:
    script = Script("a")
    script.start("a", "slow", 1)
    assert "unfinished: [a]" in render(script.model)


def test_changes_are_reported_by_version() -> None:
    script = Script("a", "b")
    script.run("a", ("one", 1))
    before = script.model.version
    script.run("b", ("one", 1))
    changed = [cell.host for cell in script.model.cells.values() if cell.version > before]
    assert changed == ["b"]
