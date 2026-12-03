"""Retention: how long run output and the activity (audit) log are kept.

The instance's ``instance.yml`` sets the defaults (``retention.runs`` with ``days`` and
``keep``, ``retention.activity.days``); a project's ``project.yml`` may set its own for its
runs. Nothing set means forever. Once a day a sweep removes runs past their limits (finished
ones only, with what they left in the artifact store) and activity entries past theirs, and
records in each organization's activity log how much it removed. The activity log is never
kept for less than 30 days, so it cannot be quietly emptied.
"""

# =============================================================================
# Imports
# =============================================================================

import datetime
import logging
import threading

from typing import Any

from ansible_log_viewer.activity     import ActivityLog
from ansible_log_viewer.config.kinds import ACTIVITY_FLOOR_DAYS
from ansible_log_viewer.config.model import Config
from ansible_log_viewer.org_routes   import run_place
from ansible_log_viewer.runs         import RunStore


# =============================================================================
# Constants
# =============================================================================

LOGGER      = logging.getLogger(__name__)
SWEEP_EVERY = 24 * 60 * 60
FIRST_AFTER = 10 * 60
RUNNING     = "running"
ACTOR       = "antsible (retention)"


# =============================================================================
# Core Logic
# =============================================================================

class Retention:
    """Applies the retention settings, once a day."""

    def __init__(self, config_of: Any, store: RunStore, activity: ActivityLog,
                 forget: Any = None) -> None:
        self._config_of = config_of
        self._store     = store
        self._activity  = activity
        self._forget    = forget or (lambda _organization, _run_id: None)
        self._stop      = threading.Event()

    def start(self) -> None:
        """Sweep in the background: first after a few minutes, then daily."""
        threading.Thread(target=self._loop, daemon=True, name="retention").start()

    def stop(self) -> None:
        """Stop sweeping."""
        self._stop.set()

    def _loop(self) -> None:
        wait = FIRST_AFTER
        while not self._stop.wait(wait):
            try:
                self.sweep(datetime.datetime.now(datetime.timezone.utc))
            except Exception:  # A sweep that fails is tried again tomorrow.
                LOGGER.exception("The retention sweep failed")
            wait = SWEEP_EVERY

    def sweep(self, now: datetime.datetime) -> dict[str, dict[str, int]]:
        """Remove what is past its limits. Returns, by organization, how much went."""
        config: Config = self._config_of()
        removed: dict[str, dict[str, int]] = {}
        for organization, runs in self._expired_runs(config, now).items():
            gone = 0
            for run_id in runs:
                if self._store.delete(run_id):
                    self._forget(organization, run_id)
                    gone += 1
            if gone:
                removed.setdefault(organization, {})["runs"] = gone
        days = config.instance.retention.get("activity", {}).get("days")
        if days:
            before = now - datetime.timedelta(days=max(days, ACTIVITY_FLOOR_DAYS))
            for organization in config.organizations:
                gone = self._activity.prune(organization, before)
                if gone:
                    removed.setdefault(organization, {})["activity entries"] = gone
        for organization, counts in removed.items():
            detail = ", ".join(f"{count} {what}" for what, count in counts.items())
            self._activity.record(organization, ACTOR, "retention.sweep", detail=detail)
            LOGGER.info("Retention removed %s in %s", detail, organization)
        return removed

    def _expired_runs(self, config: Config, now: datetime.datetime) -> dict[str, list[str]]:
        """Finished runs past their project's (or the instance's) limits, by organization."""
        default = config.instance.retention.get("runs", {})
        groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for run in self._store.list_runs():
            if run["outcome"] == RUNNING:
                continue
            organization, _ = run_place(config, run.get("organization"), run.get("project"))
            if organization is None:
                continue
            groups.setdefault((organization.slug, run.get("project") or ""), []).append(run)
        expired: dict[str, list[str]] = {}
        for (slug, project_slug), runs in groups.items():
            project = config.organizations[slug].projects.get(project_slug)
            rules = (project.retention if project is not None and project.retention else default)
            if not rules:
                continue
            runs.sort(key=lambda run: run.get("started") or 0, reverse=True)
            oldest = (now - datetime.timedelta(days=rules["days"])).timestamp() \
                if "days" in rules else None
            for index, run in enumerate(runs):
                started = run.get("started") or 0
                if (rules.get("keep") is not None and index >= rules["keep"]) or \
                        (oldest is not None and started < oldest):
                    expired.setdefault(slug, []).append(run["id"])
        return expired
