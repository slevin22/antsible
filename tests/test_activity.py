"""The activity log: a flood of refusals from one person is counted rather than listed."""

from pathlib import Path

import pytest

from antsible.activity import ActivityLog



def test_a_flood_of_refusals_is_counted_not_listed(tmp_path: Path,
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    from antsible import activity as activity_module
    clock = [1000.0]
    monkeypatch.setattr(activity_module.time, "monotonic", lambda: clock[0])
    log = ActivityLog(tmp_path)
    for _ in range(40):
        log.record("web", "pam:mallory", "refused", thing="credential:deploy")
    log.record("web", "pam:sam", "refused", thing="credential:deploy")
    entries = log.latest("web")
    assert sum(entry["who"] == "pam:mallory" for entry in entries) == 5
    assert sum(entry["who"] == "pam:sam" for entry in entries) == 1
    clock[0] += 61
    log.record("web", "pam:mallory", "refused", thing="credential:deploy")
    latest = log.latest("web")
    notes = [entry for entry in latest if entry["outcome"] == "counted"]
    assert len(notes) == 1 and "35 more refusals" in notes[0]["detail"]
    # Other actions are never capped.
    for _ in range(10):
        log.record("web", "pam:mallory", "credential.set", thing="credential:deploy")
    assert sum(entry["action"] == "credential.set" for entry in log.latest("web")) == 10
