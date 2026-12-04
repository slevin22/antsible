"""Deleting runs from the history, one by one or all at once.

Only finished runs are deleted, only runs the person may see, and only where they may delete:
``run.delete`` on the run's project (or, for runs with no organization, instance
administrators). Each deletion removes the run's events and its launch record, and is recorded
in the activity log.
"""

# =============================================================================
# Imports
# =============================================================================

from http   import HTTPStatus
from typing import Any

from antsible.activity      import who
from antsible.auth.identity import Identity
from antsible.routes.auth   import Reply, problem
from antsible.access       import may
from antsible.routes.orgs   import NOT_FOUND, OrgRoutes, run_place
from antsible.running       import Runner
from antsible.runs          import RUNNING, RunStore


# =============================================================================
# Constants
# =============================================================================

MAX_AT_ONCE = 5000


# =============================================================================
# Helpers
# =============================================================================

def _organization_of(body: dict[str, Any]) -> str:
    found = body.get("org")
    return found if isinstance(found, str) else ""


# =============================================================================
# Core Logic
# =============================================================================

class RunHistory:
    """Answers requests to delete runs."""

    def __init__(self, orgs: OrgRoutes, store: RunStore, runner: Runner | None) -> None:
        self.orgs   = orgs
        self.store  = store
        self.runner = runner

    def _deletable(self, person: Identity | None, slug: str,
                   runs: list[dict[str, Any]] | None = None) -> dict[str, dict[str, Any]]:
        """The finished runs in an organization's history that a person may delete."""
        config = self.orgs.watcher.config
        found  = {}
        everywhere = self.orgs.is_admin(person)
        seen = runs if runs is not None else self.orgs.runs_in(person, slug,
                                                              self.store.list_runs())
        for run in seen:
            if run["outcome"] == RUNNING:
                continue
            organization, thing = run_place(config, run.get("organization"), run.get("project"),
                                            run.get("read_inventory"))
            allowed = (everywhere or (organization is not None
                                      and may(organization, person, "run.delete", thing)))
            if allowed:
                found[run["id"]] = run
        return found

    def _delete(self, person: Identity | None, slug: str, runs: list[dict[str, Any]]) -> int:
        deleted = 0
        for run in runs[:MAX_AT_ONCE]:
            if not self.store.delete(run["id"]):
                continue
            deleted += 1
            place = run.get("organization") or slug
            if self.runner is not None and place:
                self.runner.forget(place, run["id"])
            if place:
                self.orgs.activity.record(place, who(person), "run.delete",
                                          thing=f"run:{run['id']}")
        return deleted

    def delete(self, person: Identity | None, _age: float | None, body: dict[str, Any]) -> Reply:
        """Delete the named runs. Runs that are running, unknown or not the person's to delete
        are left, and counted."""
        slug   = _organization_of(body)
        wanted = body.get("runs")
        if not isinstance(wanted, list) or not all(isinstance(item, str) for item in wanted):
            return problem("Name the runs to delete.", HTTPStatus.UNPROCESSABLE_ENTITY)
        allowed = self._deletable(person, slug)
        chosen  = [allowed[item] for item in dict.fromkeys(wanted) if item in allowed]
        if wanted and not chosen:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        deleted = self._delete(person, slug, chosen)
        return Reply({"deleted": deleted, "kept": len(set(wanted)) - deleted})

    def clear(self, person: Identity | None, _age: float | None, body: dict[str, Any]) -> Reply:
        """Delete every finished run in the organization that the person may delete."""
        slug = _organization_of(body)
        return Reply({"deleted": self._delete(person, slug,
                                              list(self._deletable(person, slug).values()))})

    def can_delete(self, person: Identity | None, slug: str,
                   runs: list[dict[str, Any]] | None = None) -> set[str]:
        """Which runs the person could delete now, for the Runs page; of ``runs`` (already
        those the person sees) when given, rather than listing them all again."""
        return set(self._deletable(person, slug, runs))
