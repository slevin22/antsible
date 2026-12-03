"""Retention: run output and activity entries removed past their limits, and said so."""

# =============================================================================
# Imports
# =============================================================================

import datetime
import json

from pathlib import Path

from antsible.activity      import ActivityLog
from antsible.config.loader import load_config
from antsible.retention     import Retention
from antsible.runs          import RunStore

from test_config import write


# =============================================================================
# Helpers
# =============================================================================

NOW = datetime.datetime(2026, 12, 3, 12, 0, tzinfo=datetime.timezone.utc)


def run(runs: Path, run_id: str, project: str, days_ago: float, finished: bool = True) -> None:
    started = (NOW - datetime.timedelta(days=days_ago)).timestamp()
    events = [{"type": "run_start", "t": started, "playbook": "site.yml",
               "organization": "web", "project": project}]
    if finished:
        events.append({"type": "run_end", "t": started + 60, "outcome": "ok"})
    folder = runs / run_id
    folder.mkdir(parents=True)
    (folder / "events.jsonl").write_text("".join(json.dumps(event) + "\n" for event in events))


def setup(tmp_path: Path, instance: str, project: str = "") -> tuple[Retention, Path, ActivityLog]:
    root = tmp_path / "antsible.d"
    write(root, "instance.yml", instance)
    write(root, "orgs/web/org.yml", "name: Web\n")
    write(root, "orgs/web/projects/site/project.yml",
          "name: Site\nrepository: { path: /srv }\n" + project)
    write(root, "orgs/web/projects/docs/project.yml", "name: Docs\nrepository: { path: /srv }\n")
    config = load_config(root)
    assert config.problems == []
    runs = tmp_path / "runs"
    activity = ActivityLog(tmp_path / "state")
    forgotten: list[str] = []
    retention = Retention(lambda: config, RunStore(runs), activity,
                          lambda _org, run_id: forgotten.append(run_id))
    return retention, runs, activity


# =============================================================================
# Tests
# =============================================================================

def test_runs_past_age_or_count_go_and_running_ones_stay(tmp_path: Path) -> None:
    retention, runs, activity = setup(tmp_path, "retention:\n  runs: { days: 30, keep: 2 }\n")
    run(runs, "20261201-a", "site", 2)
    run(runs, "20261130-b", "site", 3)
    run(runs, "20261129-c", "site", 4)
    run(runs, "20261001-d", "docs", 60)
    run(runs, "20260901-e", "docs", 90, finished=False)
    removed = retention.sweep(NOW)
    assert removed == {"web": {"runs": 2}}
    left = sorted(path.name for path in runs.iterdir())
    assert left == ["20260901-e", "20261130-b", "20261201-a"]
    assert activity.latest("web")[0]["action"] == "retention.sweep"


def test_a_project_may_keep_its_runs_longer(tmp_path: Path) -> None:
    retention, runs, _ = setup(tmp_path, "retention:\n  runs: { days: 7 }\n",
                               "retention: { days: 365 }\n")
    run(runs, "20261001-a", "site", 60)
    run(runs, "20261002-b", "docs", 60)
    retention.sweep(NOW)
    assert sorted(path.name for path in runs.iterdir()) == ["20261001-a"]


def test_zero_keeps_a_projects_runs_for_ever(tmp_path: Path) -> None:
    retention, runs, _ = setup(tmp_path, "retention:\n  runs:\n    days: 7\n    keep: 1\n",
                               "retention:\n  days: 0\n  keep: 0\n")
    for index in range(3):
        run(runs, f"2020010{index}-a", "site", 2000 + index)
    run(runs, "20261002-b", "docs", 60)
    retention.sweep(NOW)
    assert sorted(path.name for path in runs.iterdir()) == ["20200100-a", "20200101-a",
                                                             "20200102-a"]


def test_nothing_set_keeps_everything(tmp_path: Path) -> None:
    retention, runs, _ = setup(tmp_path, "name: Antsible\n")
    run(runs, "20200101-a", "site", 2000)
    assert retention.sweep(NOW) == {}
    assert (runs / "20200101-a").exists()


def test_activity_is_pruned_but_never_below_the_floor(tmp_path: Path) -> None:
    root = tmp_path / "antsible.d"
    write(root, "instance.yml", "retention:\n  activity: { days: 5 }\n")
    write(root, "orgs/web/org.yml", "name: Web\n")
    assert any("30" in problem.message for problem in load_config(root).problems)

    retention, _, activity = setup(tmp_path / "b", "retention:\n  activity: { days: 30 }\n")
    path = tmp_path / "b" / "state" / "orgs" / "web" / "activity.jsonl"
    path.parent.mkdir(parents=True)
    old = (NOW - datetime.timedelta(days=40)).isoformat(timespec="seconds")
    new = (NOW - datetime.timedelta(days=3)).isoformat(timespec="seconds")
    path.write_text(json.dumps({"time": old, "action": "old"}) + "\n"
                    + json.dumps({"time": new, "action": "new"}) + "\n")
    removed = retention.sweep(NOW)
    assert removed == {"web": {"activity entries": 1}}
    actions = [entry["action"] for entry in activity.latest("web")]
    assert actions == ["retention.sweep", "new"]
