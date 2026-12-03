"""Web routes for schedules: what each does and when, and pausing one.

Pausing writes ``paused:`` into the schedule's file, through the same checked save as any other
change, so the file and the page always agree.
"""

# =============================================================================
# Imports
# =============================================================================

import datetime
import hashlib
import re

from http   import HTTPStatus
from typing import Any

from ansible_log_viewer.access          import WHOLE_ORGANIZATION, Thing
from ansible_log_viewer.auth.identity   import Identity
from ansible_log_viewer.auth_routes     import Reply, problem
from ansible_log_viewer.config_edits    import ConfigEdits
from ansible_log_viewer.org_routes      import NOT_FOUND
from ansible_log_viewer.schedule_rules  import (RuleProblem, describe, next_times, parse_cron,
                                                parse_every, zone)
from ansible_log_viewer.scheduler       import OWN, Scheduler, timing_of


# =============================================================================
# Constants
# =============================================================================

SHOWN_NEXT   = 5
AGENDA_DAYS  = 7
AGENDA_MAX   = 200
PAUSED_LINE  = re.compile(r"^paused:.*$", re.MULTILINE)


# =============================================================================
# Core Logic
# =============================================================================

class ScheduleRoutes:
    """Answers schedule requests; the server only passes them on."""

    def __init__(self, scheduler: Scheduler, edits: ConfigEdits) -> None:
        self.scheduler = scheduler
        self.orgs      = scheduler.orgs
        self.edits     = edits

    def schedules_of(self, person: Identity | None, slug: str) -> Reply:
        """Every schedule a person may see, with when it runs next and what it did last."""
        organization = self.scheduler.launches.organization_for(person, slug)
        if organization is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        now    = datetime.datetime.now(datetime.timezone.utc)
        state  = self.scheduler.state_of(organization.slug)
        listed = []
        week   = now + datetime.timedelta(days=AGENDA_DAYS)

        def entry(schedule: Any, project_slug: str, project_name: str, can_edit: bool,
                  ) -> dict[str, Any]:
            try:
                place   = zone(schedule.timezone)
                timing  = timing_of(schedule)
                words   = describe(timing, schedule.timezone)
                coming  = next_times(timing, place, now, AGENDA_MAX)
            except RuleProblem as wrong:
                words, coming = str(wrong), []
            record = state.get(f"{project_slug or OWN}/{schedule.slug}", {})
            return {
                "project": project_slug, "project_name": project_name,
                "slug": schedule.slug, "name": schedule.name,
                "description": schedule.description, "group": list(schedule.group),
                "kind": schedule.kind, "target": schedule.target, "rule": schedule.rule,
                "cron": schedule.cron, "timezone": schedule.timezone, "words": words,
                "if_running": schedule.if_running, "paused": schedule.paused,
                "values": schedule.values, "answers": schedule.answers, "file": schedule.file,
                "next": [moment.isoformat() for moment in coming[:SHOWN_NEXT]],
                "week": [moment.isoformat() for moment in coming if moment <= week],
                "last_time": record.get("last_time"), "last_result": record.get("last_result"),
                "last_run": record.get("last_run"), "last_kind": record.get("last_kind"),
                "can_edit": can_edit,
            }

        for project in sorted(organization.projects.values(), key=lambda item: item.name.lower()):
            thing = Thing("project", project.name)
            if not self.orgs.allows(organization, person, "schedule.view", thing):
                continue
            can_edit = self.orgs.is_admin(person) or self.orgs.allows(
                organization, person, "config.edit", thing)
            listed += [entry(schedule, project.slug, project.name, can_edit) for schedule in
                       sorted(project.schedules.values(), key=lambda item: item.name.lower())]
        # Inventory reads, for those who may see the inventory; changed by those who may
        # change the organization's files.
        can_edit = self.orgs.is_admin(person) or self.orgs.allows(
            organization, person, "config.edit", WHOLE_ORGANIZATION)
        for schedule in sorted(organization.schedules.values(), key=lambda item: item.name.lower()):
            inventory = organization.inventories.get(schedule.target)
            if inventory is not None and self.orgs.allows(
                    organization, person, "inventory.view", Thing("inventory", inventory.name)):
                listed.append(entry(schedule, "", "Inventory reads", can_edit))
        return Reply(listed)

    def preview(self, _person: Identity | None, _age: float | None, body: dict[str, Any]) -> Reply:
        """A rule in plain words and its next times, or why it cannot be read, for the form."""
        rule, timezone = body.get("rule"), body.get("timezone") or "UTC"
        if not isinstance(rule, str) or not isinstance(timezone, str) or len(rule) > 200:
            return problem("Give a rule.", HTTPStatus.UNPROCESSABLE_ENTITY)
        try:
            timing = parse_cron(rule) if body.get("cron") else parse_every(rule)
            place  = zone(timezone)
        except RuleProblem as wrong:
            return Reply({"error": str(wrong), "words": "", "next": []})
        now = datetime.datetime.now(datetime.timezone.utc)
        return Reply({"error": "", "words": describe(timing, timezone),
                      "next": [moment.isoformat() for moment in next_times(timing, place, now,
                                                                           SHOWN_NEXT)]})

    def set_paused(self, person: Identity | None, age: float | None, body: dict[str, Any]) -> Reply:
        """Pause or resume a schedule by writing ``paused:`` in its file."""
        organization = self.scheduler.launches.organization_for(person, body.get("org"))
        # No project names one of the organization's own schedules (an inventory read).
        project  = organization.projects.get(body.get("project", "")) if organization else None
        owner    = project if project is not None or body.get("project") else organization
        schedule = owner.schedules.get(body.get("schedule", "")) if owner else None
        paused   = body.get("paused")
        if organization is None or schedule is None \
                or not isinstance(paused, bool):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        path = self.edits.root / schedule.file
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        line = f"paused: {'true' if paused else 'false'}"
        changed = PAUSED_LINE.sub(line, text, count=1) if PAUSED_LINE.search(text) \
            else f"{text.rstrip(chr(10))}\n{line}\n"
        return self.edits.save(person, age, {
            "path": schedule.file, "text": changed,
            "base": hashlib.sha256(text.encode("utf-8")).hexdigest()})
