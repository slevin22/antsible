"""The scheduler: due schedules run once, overlap is handled as each file says, and nothing
fires for times before Antsible saw the schedule."""

# =============================================================================
# Imports
# =============================================================================

import datetime
import time

from pathlib import Path
from typing  import Any

import pytest

from antsible.activity         import ActivityLog
from antsible.config.watcher   import ConfigWatcher
from antsible.routes.launch    import LaunchRoutes
from antsible.routes.orgs      import OrgRoutes
from antsible.projects         import ProjectFiles
from antsible.running          import Runner
from antsible.scheduler        import Scheduler
from antsible.survey_options   import SurveyOptions
from antsible.vault.store      import Vault
from antsible.routes.workflows import WorkflowRoutes

from test_config     import write
from test_routes_orgs import FakeAuth


# =============================================================================
# Constants
# =============================================================================

PLAYBOOK = """\
- name: Step
  hosts: all
  gather_facts: false
  tasks:
    - name: Wait if asked
      ansible.builtin.command: "sleep {{ pause | default(0) }}"
      changed_when: false
"""

INVENTORY = "localhost ansible_connection=local ansible_python_interpreter=/usr/local/bin/python3\n"
TEMPLATE  = "name: Step\nplaybook: site.yml\ninventory: inventory.ini\nask: [vars]\n"

SCHEDULES = {
    "quick" : "name: Quick\nrun: step\nevery: 15 minutes\n",
    "slow"  : "name: Slow\nrun: step\nevery: 15 minutes\nvars: { pause: 8 }\n",
    "flow"  : "name: Flow\nworkflow: release\nevery: 15 minutes\n",
    "paused": "name: Paused\nrun: step\nevery: 15 minutes\npaused: true\n",
}

# A quarter past noon is a quarter-hour boundary.
NOON = datetime.datetime(2026, 12, 2, 12, 0, 30, tzinfo=datetime.timezone.utc).timestamp()


# =============================================================================
# Helpers
# =============================================================================

class Clock:
    def __init__(self) -> None:
        self.now = NOON

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def setup(tmp_path: Path) -> tuple[Scheduler, Clock]:
    site = tmp_path / "site"
    write(site, "site.yml", PLAYBOOK)
    write(site, "inventory.ini", INVENTORY)
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", "name: Web\n")
    write(root, "orgs/web/projects/site/project.yml",
          f"name: Site\nrepository: {{ path: {site} }}\n")
    write(root, "orgs/web/projects/site/templates/step.yml", TEMPLATE)
    write(root, "orgs/web/projects/site/workflows/release.yml",
          "name: Release\nsteps:\n  one: { run: step }\n")
    for name, text in SCHEDULES.items():
        write(root, f"orgs/web/projects/site/schedules/{name}.yml", text)
    watcher = ConfigWatcher(root)
    assert watcher.config.problems == []
    auth: Any = FakeAuth(require_sign_in=False)
    orgs   = OrgRoutes(watcher, ActivityLog(tmp_path / "state"), auth)
    files  = ProjectFiles(tmp_path / "state")
    runner = Runner(tmp_path / "runs", tmp_path / "state", Vault(tmp_path / "state", None),
                    files, lambda _: {})
    launches = LaunchRoutes(orgs, runner, SurveyOptions(runner, files, tmp_path / "state"))
    clock = Clock()
    return Scheduler(launches, WorkflowRoutes(launches, tmp_path / "state"), tmp_path / "state",
                     clock), clock


def wait_for_runs(scheduler: Scheduler) -> None:
    # Up to 90 s: a scheduled run sleeps 8 s, and a busy machine runs Ansible slowly.
    for _ in range(900):
        state = scheduler.state_of("web")
        runs  = [scheduler.launches.runner.record("web", record["last_run"])
                 for record in state.values() if record.get("last_kind") == "template"]
        if all(run is not None and run.state not in ("queued", "running") for run in runs):
            return
        time.sleep(0.1)
    raise AssertionError("the scheduled runs never ended")


# =============================================================================
# Tests
# =============================================================================

def test_nothing_fires_before_its_time(setup: Any) -> None:
    scheduler, clock = setup
    assert scheduler.tick() == []
    clock.now += 10 * 60
    assert scheduler.tick() == []


def test_due_schedules_fire_once_and_paused_ones_do_not(setup: Any) -> None:
    scheduler, clock = setup
    clock.now += 15 * 60
    done = scheduler.tick()
    assert sorted(item.split()[1] for item in done) == ["flow", "quick", "slow"]
    assert scheduler.tick() == []
    state = scheduler.state_of("web")
    record = scheduler.launches.runner.record("web", state["site/quick"]["last_run"])
    assert record is not None and record.who == "schedule:Quick"
    assert record.extra == {"schedule": "site/quick"}
    assert state["site/flow"]["last_kind"] == "workflow"
    wait_for_runs(scheduler)


def test_one_failing_schedule_never_stops_the_others(setup: Any, monkeypatch: Any) -> None:
    scheduler, clock = setup
    original = scheduler._fire
    def fire(organization: Any, project: Any, schedule: Any, record: Any, due: Any) -> str:
        if schedule.name == "Quick":
            raise OSError("the disk is full")
        return original(organization, project, schedule, record, due)
    monkeypatch.setattr(scheduler, "_fire", fire)
    clock.now += 15 * 60
    done = scheduler.tick()
    assert any("failed (OSError)" in item for item in done)
    assert any(item.split()[1] in ("slow", "flow") for item in done if "failed" not in item)
    assert scheduler.state_of("web")["site/quick"]["checked"]
    wait_for_runs(scheduler)


def test_a_clock_set_back_does_not_silence_schedules(setup: Any) -> None:
    scheduler, clock = setup
    clock.now += 15 * 60
    scheduler.tick()
    wait_for_runs(scheduler)
    clock.now -= 6 * 60 * 60
    scheduler.tick()
    clock.now += 15 * 60
    assert [item for item in scheduler.tick() if "quick" in item]
    wait_for_runs(scheduler)


def test_a_schedule_still_running_is_skipped_and_missed_times_fire_once(setup: Any) -> None:
    scheduler, clock = setup
    clock.now += 15 * 60
    scheduler.tick()
    clock.now += 15 * 60
    second = scheduler.tick()
    assert "skipped slow" in second
    clock.now += 3 * 60 * 60
    third = [item for item in scheduler.tick() if "quick" in item]
    assert len(third) == 1
    wait_for_runs(scheduler)


def test_the_page_lists_schedules_and_pausing_writes_the_file(setup: Any) -> None:
    from antsible.config.edits     import ConfigEdits
    from antsible.routes.schedules import ScheduleRoutes

    scheduler, clock = setup
    routes = ScheduleRoutes(scheduler, ConfigEdits(scheduler.orgs))
    listed = {item["slug"]: item for item in routes.schedules_of(None, "web").body}
    assert listed["quick"]["words"] == "Every 15 minutes (UTC)"
    assert len(listed["quick"]["next"]) == 5 and listed["paused"]["paused"]
    reply = routes.set_paused(None, None, {"org": "web", "project": "site", "schedule": "quick",
                                           "paused": True})
    assert reply.status == 200, reply.body
    text = (routes.edits.root / "orgs/web/projects/site/schedules/quick.yml").read_text()
    assert text.endswith("paused: true\n")
    clock.now += 15 * 60
    assert not any("quick" in item for item in scheduler.tick())
    routes.set_paused(None, None, {"org": "web", "project": "site", "schedule": "quick",
                                   "paused": False})
    quick = routes.edits.root / "orgs/web/projects/site/schedules/quick.yml"
    assert "paused: false" in quick.read_text()
    wait_for_runs(scheduler)


def test_answers_are_filled_as_a_schedule_fires_and_then_checked(setup: Any, tmp_path: Path,
                                                                  monkeypatch: Any) -> None:
    scheduler, clock = setup
    root = tmp_path / "antsible.d/orgs/web/projects/site"
    write(root, "templates/where.yml", "name: Where\nplaybook: site.yml\ninventory: inventory.ini\n"
          "limit: \"{{ survey.where }}\"\nsurvey:\n  where: { type: text }\n")
    write(root, "schedules/named.yml",
          "name: localhost\nrun: where\nevery: 15 minutes\n"
          "answers: { where: \"{{ schedule.name }}\" }\n")
    write(root, "schedules/typo.yml",
          "name: Typo\nrun: where\nevery: 15 minutes\n"
          "answers: { where: \"{{ shedule.name }}\" }\n")
    watcher = scheduler.orgs.watcher
    assert watcher.check() and watcher.config.problems == []
    scheduler.tick()
    started: list[Any] = []
    monkeypatch.setattr(scheduler.launches.runner, "launch",
                        lambda launch: started.append(launch) or "r1")
    clock.now += 15 * 60
    scheduler.tick()
    assert [(launch.answers["where"], launch.limit) for launch in started
            if launch.template.name == "Where"] == [("localhost", "localhost")]
    assert "Nothing is called shedule.name" in scheduler.state_of("web")["site/typo"]["last_result"]


class Reads:
    """Stands in for the inventory store: which inventories were read."""

    def __init__(self) -> None:
        self.read: list[str] = []

    def sync(self, _organization: Any, slug: str, source: str = "", _by: str = "") -> bool:
        self.read.append(f"{slug}/{source}" if source else slug)
        return True


def test_the_organization_reads_inventories_on_schedule(setup: Any, tmp_path: Path) -> None:
    scheduler, clock = setup
    root = tmp_path / "antsible.d/orgs/web"
    write(root, "inventories/prod/inventory.yml", "name: Prod\n")
    write(root, "schedules/read-prod.yml", "name: Read prod\nread: prod\nevery: 15 minutes\n")
    assert scheduler.orgs.watcher.check() and scheduler.orgs.watcher.config.problems == []
    reads: Any = Reads()
    scheduler.inventories = reads
    scheduler.tick()
    clock.now += 15 * 60
    assert "read read-prod" in scheduler.tick()
    assert reads.read == ["prod"]
    assert scheduler.state_of("web")["_organization/read-prod"]["last_result"] == "started"


def test_ticks_with_nothing_to_do_write_nothing(setup: Any, monkeypatch: Any) -> None:
    scheduler, clock = setup
    saved: list[str] = []
    original = scheduler._save
    monkeypatch.setattr(scheduler, "_save", lambda slug, state: (saved.append(slug),
                                                                 original(slug, state))[1])
    scheduler.tick()
    first = len(saved)
    for _ in range(5):
        clock.now += 15
        assert scheduler.tick() == []
    assert len(saved) == first
    # The checked time alone is still written now and then.
    clock.now += 6 * 60
    scheduler.tick()
    assert len(saved) > first
