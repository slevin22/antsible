"""Running schedules on time.

A thread looks every few seconds for schedules whose next time has come, and launches their
template or workflow as ``schedule:<name>``, with the values and answers their file gives,
checked as a person's launch would be. When the last run a schedule started is still going,
``if_running`` decides: skip this time, queue another run behind it, or run anyway.

What each schedule did last is kept in ``state/orgs/<org>/schedules.json``. Times missed while
Antsible was stopped fire once, not once each; a schedule never fires for times before it was
first seen.
"""

# =============================================================================
# Imports
# =============================================================================

import datetime
import json
import logging
import os
import threading
import time

from collections.abc import Callable
from functools       import partial
from pathlib         import Path
from typing          import Any

from antsible.config.model      import Organization, Project, Schedule
from antsible.config.references import find_template, find_workflow
from antsible.config.survey     import answers_problem, with_defaults
from antsible.inventory_store   import InventoryStore
from antsible.routes.launch     import LaunchRoutes, fill_values, launch_values
from antsible.running           import Launch, LaunchRefused
from antsible.schedule_rules    import RuleProblem, Timing, next_times, parse_cron, \
                                                 parse_every, zone
from antsible.templating       import ConditionFailed, fill_answers, now_facts
from antsible.routes.workflows import WorkflowRoutes


# =============================================================================
# Constants
# =============================================================================

LOOK_EVERY_S = 15
# How often the time of the last check alone is written. After a restart, times missed while
# stopped are found from it, so it may lag by at most this long (a paused schedule that is
# resumed, then Antsible restarted within this time, may fire once for a time in the pause).
CHECKED_SAVE_S = 300
STATE_FILE   = "schedules.json"
ORGS_FOLDER  = "orgs"
UTC          = datetime.timezone.utc

LOGGER = logging.getLogger(__name__)


# =============================================================================
# Helpers
# =============================================================================

def timing_of(schedule: Schedule) -> Timing:
    """A schedule's rule, read. Raises RuleProblem (loading has already checked it)."""
    return parse_cron(schedule.rule) if schedule.cron else parse_every(schedule.rule)


# The organization's own schedules (inventory reads) are kept under this, which no project's
# folder name can be.
OWN = "_organization"


def key_of(project: Project | None, schedule: Schedule) -> str:
    return f"{project.slug if project else OWN}/{schedule.slug}"


def _iso(moment: datetime.datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="seconds")


def _without_checked(state: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {key: {name: value for name, value in record.items() if name != "checked"}
            for key, record in state.items()}


def _parse(text: str) -> datetime.datetime | None:
    try:
        return datetime.datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None


# =============================================================================
# Core Logic
# =============================================================================

class Scheduler:
    """Fires due schedules and remembers what each did."""

    def __init__(self, launches: LaunchRoutes, workflows: WorkflowRoutes, state_dir: Path,
                 clock: Callable[[], float] = time.time) -> None:
        self.launches  = launches
        self.workflows = workflows
        self.orgs      = launches.orgs
        self._state    = state_dir / ORGS_FOLDER
        self._clock    = clock
        self._lock     = threading.Lock()
        self._started  = datetime.datetime.fromtimestamp(clock(), UTC)
        self._stop     = threading.Event()
        # Each organization's state as last read or written, what is on disk without the
        # ``checked`` times, and when it was last written: ticks write only on real change.
        self._memory : dict[str, dict[str, dict[str, Any]]] = {}
        self._on_disk: dict[str, dict[str, dict[str, Any]]] = {}
        self._written: dict[str, float] = {}
        # What reads inventories, set by the server when it has one.
        self.inventories: InventoryStore | None = None

    # -- state ----------------------------------------------------------------

    def _path(self, organization: str) -> Path:
        folder = self._state / organization
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        return folder / STATE_FILE

    def state_of(self, organization: str) -> dict[str, dict[str, Any]]:
        """What each schedule in an organization did last, by project/schedule."""
        try:
            found = json.loads(self._path(organization).read_text())
        except (OSError, ValueError):
            return {}
        return found if isinstance(found, dict) else {}

    def _save(self, organization: str, state: dict[str, dict[str, Any]]) -> None:
        path      = self._path(organization)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(state))
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)

    # -- deciding -------------------------------------------------------------

    def next_time(self, schedule: Schedule, after: datetime.datetime,
                  ) -> datetime.datetime | None:
        try:
            found = next_times(timing_of(schedule), zone(schedule.timezone), after, 1)
        except RuleProblem:
            return None
        return found[0] if found else None

    def _still_going(self, organization: str, record: dict[str, Any]) -> bool:
        run = record.get("last_run")
        if not run:
            return False
        if record.get("last_kind") == "workflow":
            found = self.workflows.engine.record(organization, run)
            return found is not None and found.state == "running"
        launch = self.launches.runner.record(organization, run)
        return launch is not None and launch.state in ("queued", "running")

    def tick(self) -> list[str]:
        """Fire every schedule that is due now. Returns what was done, for tests and logs. One
        schedule that fails never stops the others, nor the record of what was checked."""
        now  = datetime.datetime.fromtimestamp(self._clock(), UTC)
        done = []
        with self._lock:
            for organization in self.orgs.watcher.config.organizations.values():
                state = self._memory.get(organization.slug)
                if state is None:
                    state = self.state_of(organization.slug)
                    self._on_disk[organization.slug] = _without_checked(state)
                    self._written[organization.slug] = now.timestamp()
                for project in organization.projects.values():
                    for schedule in project.schedules.values():
                        record = state.setdefault(key_of(project, schedule), {})
                        due    = self._due(schedule, record, now)
                        if due is not None:
                            done.append(self._safely(schedule, partial(
                                self._fire, organization, project, schedule, record, due)))
                for schedule in organization.schedules.values():
                    record = state.setdefault(key_of(None, schedule), {})
                    due    = self._due(schedule, record, now)
                    if due is not None:
                        done.append(self._safely(schedule, partial(
                            self._read, organization, schedule, record, due)))
                self._memory[organization.slug] = state
                self._save_if_changed(organization.slug, state, now.timestamp())
        return done

    def _save_if_changed(self, slug: str, state: dict[str, dict[str, Any]], moment: float,
                         ) -> None:
        """Write the state when something besides ``checked`` changed (which goes along with
        it), or when the checked times alone are CHECKED_SAVE_S old."""
        core = _without_checked(state)
        if core == self._on_disk.get(slug) and moment - self._written.get(slug, 0) < CHECKED_SAVE_S:
            return
        try:
            self._save(slug, state)
        except OSError as error:
            LOGGER.warning("Schedules of %s: their state could not be saved: %s", slug, error)
            return
        self._on_disk[slug], self._written[slug] = core, moment

    def _due(self, schedule: Schedule, record: dict[str, Any],
             now: datetime.datetime) -> datetime.datetime | None:
        """When a schedule is due, if it is due by now; notes that it was checked."""
        after = _parse(record.get("checked", "")) or self._started
        # A clock set back leaves the last check in the future; count from now instead, or
        # schedules would wait until the clock caught up.
        after = min(after, now)
        due   = self.next_time(schedule, after)
        record["checked"] = _iso(now)
        if schedule.paused or due is None or due > now:
            return None
        return due

    @staticmethod
    def _safely(schedule: Schedule, act: Any) -> str:
        try:
            return str(act())
        except Exception as error:  # One schedule's trouble is logged, never everyone's.
            LOGGER.exception("Schedule %s could not fire", schedule.name)
            return f"{schedule.name}: failed ({type(error).__name__})"

    def _read(self, organization: Organization, schedule: Schedule, record: dict[str, Any],
              due: datetime.datetime) -> str:
        """Read an inventory again, as a schedule of the organization's."""
        record.update(last_time=_iso(due), last_kind="read")
        who = f"schedule:{schedule.name}"
        inventory = organization.inventories.get(schedule.target)
        if self.inventories is None or inventory is None:
            record["last_result"] = "refused: inventories cannot be read on this server"
            return f"refused {schedule.slug}"
        if schedule.source and inventory.source(schedule.source) is None:
            record["last_result"] = f"refused: {inventory.name} has no source {schedule.source}"
            return f"refused {schedule.slug}"
        started = self.inventories.sync(organization, inventory.slug, schedule.source, who)
        record["last_result"] = "started" if started else "skipped: it was being read already"
        self.orgs.activity.record(organization.slug, who, "inventory.sync" if started
                                  else "schedule.skip", thing=f"inventory:{inventory.name}",
                                  detail=f"schedule {schedule.name}"
                                  + (f", source {schedule.source}" if schedule.source else ""))
        return f"read {schedule.slug}" if started else f"skipped {schedule.slug}"

    def _fire(self, organization: Organization, project: Project, schedule: Schedule,
              record: dict[str, Any], due: datetime.datetime) -> str:
        record["last_time"] = _iso(due)
        who = f"schedule:{schedule.name}"
        if schedule.if_running == "skip" and self._still_going(organization.slug, record):
            record["last_result"] = "skipped: the last run was still going"
            self.orgs.activity.record(organization.slug, who, "schedule.skip",
                                      thing=f"schedule:{project.name}/{schedule.name}",
                                      detail="the last run was still going")
            return f"skipped {schedule.slug}"
        try:
            run_id = self._launch(organization, project, schedule, who)
        except LaunchRefused as refused:
            record["last_result"] = f"refused: {refused}"
            self.orgs.activity.record(organization.slug, who, "schedule.refused",
                                      thing=f"schedule:{project.name}/{schedule.name}",
                                      outcome="problems", detail=str(refused)[:300])
            return f"refused {schedule.slug}"
        record.update(last_run=run_id, last_kind=schedule.kind, last_result="started")
        self.orgs.activity.record(organization.slug, who, "schedule.run",
                                  thing=f"schedule:{project.name}/{schedule.name}",
                                  detail=f"run {run_id}")
        return f"ran {schedule.slug} as {run_id}"

    def _launch(self, organization: Organization, project: Project, schedule: Schedule,
                who: str) -> str:
        # {{ }} in a schedule's answers is filled in as it fires: the time, the schedule, the
        # project. Then the answers are checked as typed ones would be.
        context = {"now": now_facts(), "schedule": {"name": schedule.name},
                   "project": {"name": project.name}}
        try:
            given = fill_answers(schedule.answers, context)
        except ConditionFailed as unreadable:
            raise LaunchRefused(f"An answer could not be filled in: {unreadable}") from None
        if schedule.kind == "workflow":
            found_workflow = find_workflow(organization, project, schedule.target)
            if found_workflow is None:
                raise LaunchRefused(f"The workflow “{schedule.target}” is not in the config.")
            place, workflow = found_workflow
            answers = with_defaults(workflow.survey, given)
            wrong   = answers_problem(workflow.survey, answers)
            if wrong:
                raise LaunchRefused(wrong)
            return self.workflows.engine.start(organization.slug, place, workflow, who, answers,
                                               {}, "")
        found = find_template(organization, project, schedule.target)
        if found is None:
            raise LaunchRefused(f"The template “{schedule.target}” is not in the config.")
        place, template = found
        values = launch_values(template, schedule.values or None)
        if isinstance(values, str):
            raise LaunchRefused(values)
        split = self.launches.check_answers(organization, place, template, given)
        if isinstance(split, str):
            raise LaunchRefused(split)
        kept, secrets = split
        values = fill_values(values, template, place, kept, who)
        if isinstance(values, str):
            raise LaunchRefused(values)
        return self.launches.runner.launch(Launch(
            organization.slug, place, template, who, values["limit"], tuple(values["tags"]),
            tuple(values["skip_tags"]), values["check"], values["diff"], values["verbosity"],
            values["vars"], kept, secrets, "", {"schedule": f"{project.slug}/{schedule.slug}"}))

    # -- running --------------------------------------------------------------

    def start(self) -> None:
        """Look for due schedules in the background until stopped."""
        def loop() -> None:
            while not self._stop.wait(LOOK_EVERY_S):
                try:
                    self.tick()
                except Exception:
                    # One bad pass must not stop schedules for good.
                    LOGGER.exception("The scheduler's pass failed")
        threading.Thread(target=loop, daemon=True, name="scheduler").start()

    def stop(self) -> None:
        self._stop.set()
