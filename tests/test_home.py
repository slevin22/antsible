"""Run descriptions for lists, and what the Home page shows."""

# =============================================================================
# Imports
# =============================================================================

import time

from pathlib import Path
from typing  import Any

from antsible.events    import EventWriter
from antsible.home      import home_view, needs_looking_at
from antsible.redaction import Redactor
from antsible.runs      import RunStore


# =============================================================================
# Helpers
# =============================================================================

def recorded(root: Path, run_id: str, *, failing: int | None) -> EventWriter:
    """Record a run; ``failing`` hosts fail, or ``None`` leaves it still going."""
    writer = EventWriter(root / run_id, Redactor())
    writer.write_start("site.yml", "2.21", organization="web", project="site")
    writer.write("play_start", uuid="p", name="play", hosts=["a", "b", "c"])
    writer.write("task", uuid="t", name="Install", action="package", path="site.yml:3", chain=[])
    writer.write("host_start", uuid="t", host="a")
    if failing is not None:
        totals = {host: {"failures": int(index < failing), "unreachable": 0}
                  for index, host in enumerate("abc")}
        writer.write("stats", totals=totals)
        writer.write("run_end", outcome="finished")
    return writer


# =============================================================================
# Tests
# =============================================================================

def test_finished_runs_say_how_many_hosts_were_in_trouble(tmp_path: Path) -> None:
    recorded(tmp_path, "run-1", failing=2)
    recorded(tmp_path, "run-2", failing=0)
    runs = {run["id"]: run for run in RunStore(tmp_path).list_runs()}
    assert runs["run-1"]["trouble"] == 2
    assert runs["run-2"]["trouble"] == 0
    assert runs["run-1"]["ended"] is not None
    assert runs["run-1"]["project"] == "site"


def test_run_descriptions_are_kept_until_the_file_changes(tmp_path: Path) -> None:
    recorded(tmp_path, "run-1", failing=0)
    store = RunStore(tmp_path)
    first = store.list_runs()[0]
    assert store.list_runs()[0] is first

    with (tmp_path / "run-1" / "events.jsonl").open("a") as handle:
        handle.write('{"type":"notice","t":1}\n')
    assert store.list_runs()[0] is not first


def test_home_shows_progress_for_running_runs_and_trouble_for_finished(tmp_path: Path) -> None:
    recorded(tmp_path, "run-1", failing=1)
    recorded(tmp_path, "run-2", failing=None)
    store = RunStore(tmp_path)
    home  = home_view(store.list_runs(), store, 3, time.time())

    [running] = home["running"]
    assert (running["hosts"], running["busy"], running["task"]) == (3, 1, "Install")
    assert [run["id"] for run in home["needs_you"]] == ["run-1"]
    assert home["config_problems"] == 3


def test_only_recent_runs_need_looking_at() -> None:
    now = 100_000.0
    assert needs_looking_at({"outcome": "finished", "trouble": 1, "ended": now - 60}, now)
    assert not needs_looking_at({"outcome": "finished", "trouble": 1, "ended": now - 90_000}, now)
    assert not needs_looking_at({"outcome": "finished", "trouble": 0, "ended": now - 60}, now)
    assert needs_looking_at({"outcome": "interrupted", "trouble": None, "started": now - 60}, now)


def test_home_has_each_projects_last_two_weeks() -> None:
    now  = 2_000_000_000.0
    runs = [{"id": "a", "project": "site", "project_name": "Site", "outcome": "finished",
             "trouble": 0, "started": now - 3600},
            {"id": "b", "project": "site", "project_name": "Site", "outcome": "failed",
             "trouble": 1, "started": now - 7200},
            {"id": "c", "project": "site", "project_name": "Site", "outcome": "finished",
             "trouble": 0, "started": now - 20 * 86400},
            {"id": "d", "project": None, "outcome": "finished", "started": now}]
    store: Any = None
    history = home_view(runs, store, 0, now)["history"]
    assert history == [{"project": "site", "name": "Site",
                        "runs": [[now - 3600, "ok"], [now - 7200, "failed"]]}]


def test_a_run_belongs_where_the_server_placed_it_whatever_its_events_say(tmp_path: Path) -> None:
    from antsible.runs import RunStore, keep_place
    keep_place(tmp_path, "20261204-120000-site-1-abcdef", "web", "site", launched_by="local:sam")
    writer = EventWriter(tmp_path / "20261204-120000-site-1-abcdef", Redactor())
    # The run itself writes its first event, and could say it is another organization's.
    writer.write_start("site.yml", "2.21", organization="data", project="warehouse")
    writer.write("run_end", outcome="finished")
    store = RunStore(tmp_path)
    [run] = store.list_runs()
    assert (run["organization"], run["project"]) == ("web", "site")
    assert store.place(run["id"], {"organization": "data"})["organization"] == "web"
    # An events file swapped for a link is never read through.
    events = tmp_path / "20261204-120000-site-1-abcdef" / "events.jsonl"
    events.unlink()
    events.symlink_to(tmp_path / "elsewhere.jsonl")
    (tmp_path / "elsewhere.jsonl").write_text('{"type": "run_start", "t": 1}\n')
    assert store.list_runs() == []
