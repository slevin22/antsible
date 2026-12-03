"""Reading a run's event file: complete lines only, and a bad line never stops the rest."""

# =============================================================================
# Imports
# =============================================================================

import json

from pathlib import Path

from antsible.events import EVENTS_FILE, EventReader
from antsible.runs   import Run


# =============================================================================
# Tests
# =============================================================================

def test_a_corrupt_line_is_skipped_and_the_lines_after_it_are_read(tmp_path: Path) -> None:
    lines = [json.dumps({"type": "run_start", "playbook": "site.yml"}), '{"type": "task_st',
             "[1, 2]", json.dumps({"type": "run_end", "ok": True})]
    (tmp_path / EVENTS_FILE).write_text("\n".join(lines) + "\n")
    reader = EventReader(tmp_path)
    assert [event["type"] for event in reader.read_new()] == ["run_start", "run_end"]
    assert reader.skipped == 2


def test_a_line_still_being_written_waits_for_its_end(tmp_path: Path) -> None:
    path = tmp_path / EVENTS_FILE
    path.write_text(json.dumps({"type": "run_start"}) + "\n" + '{"type": "run_')
    reader = EventReader(tmp_path)
    assert len(reader.read_new()) == 1
    with path.open("a") as handle:
        handle.write('end"}\n')
    assert [event["type"] for event in reader.read_new()] == ["run_end"]
    assert reader.skipped == 0


def test_an_event_of_the_wrong_shape_does_not_break_the_run(tmp_path: Path) -> None:
    lines = [json.dumps({"type": "run_start", "playbook": "site.yml"}),
             json.dumps({"type": "host_result"}), json.dumps({"type": "run_end"})]
    (tmp_path / EVENTS_FILE).write_text("\n".join(lines) + "\n")
    run = Run(tmp_path)
    run.refresh()
    assert run.model.outcome == "finished"
