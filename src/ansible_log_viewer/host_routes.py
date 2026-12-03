"""A host's page: the inventories it is in (with their variables, secrets hidden), the runs
that reached it, its latest result per template and the facts last gathered from it. Only what
the person may see: inventories they may view and runs they may view."""

# =============================================================================
# Imports
# =============================================================================

from http   import HTTPStatus
from typing import Any

from ansible_log_viewer.auth.identity   import Identity
from ansible_log_viewer.auth_routes     import Reply, problem
from ansible_log_viewer.inventory_routes import InventoryRoutes
from ansible_log_viewer.org_routes      import NOT_FOUND, OrgRoutes
from ansible_log_viewer.running         import Runner
from ansible_log_viewer.runs            import RunStore


# =============================================================================
# Constants
# =============================================================================

# The runs listed on a host's page, newest first; the rest are on the Runs page.
MAX_RUNS = 50

# How many of its runs are looked through for facts.
FACTS_LOOK = 100


# =============================================================================
# Core logic
# =============================================================================

class HostRoutes:
    """Answers the host page's request."""

    def __init__(self, orgs: OrgRoutes, inventories: InventoryRoutes, store: RunStore,
                 runner: Runner | None) -> None:
        self.orgs        = orgs
        self.inventories = inventories
        self.store       = store
        self.runner      = runner

    def _template_of(self, organization: str, run_id: str) -> tuple[str, str] | None:
        record = self.runner.record(organization, run_id) if self.runner and organization else None
        return (record.project, record.template) if record is not None else None

    def host(self, person: Identity | None, slug: str, name: str) -> Reply:
        """One host, as the person may see it."""
        listed = self.inventories.hosts(person, slug)
        if listed.status != HTTPStatus.OK or not name:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        entry = next((host for host in listed.body["hosts"] if host["name"] == name), None)
        runs  = [run for run in self.orgs.runs_in(person, slug, self.store.list_runs())
                 if name in (run.get("hosts") or {})]
        if entry is None and not runs:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        templates = self.orgs.watcher.config.organizations.get(slug)
        shown: list[dict[str, Any]] = []
        latest: dict[tuple[str, str], dict[str, Any]] = {}
        for run in runs[:MAX_RUNS]:
            made = self._template_of(run.get("organization") or "", run["id"])
            item = {"id": run["id"], "playbook": run["playbook"], "started": run["started"],
                    "outcome": run["outcome"], "result": run["hosts"][name],
                    "project": run.get("project"), "project_name": run.get("project_name")}
            if made is not None:
                project = templates.projects.get(made[0]) if templates else None
                template = project.templates.get(made[1]) if project else None
                item["template"] = {"project": made[0], "slug": made[1],
                                    "name": template.name if template else made[1]}
                latest.setdefault(made, item)
            shown.append(item)
        facts, facts_from = {}, None
        for run in runs[:FACTS_LOOK]:
            kept = self.store.facts_of(run["id"]).get(name)
            if isinstance(kept, dict) and kept:
                facts, facts_from = kept, {"run": run["id"], "at": run["started"]}
                break
        return Reply({"name": name, "inventories": entry["in"] if entry else [],
                      "runs": shown, "more_runs": max(0, len(runs) - MAX_RUNS),
                      "latest": list(latest.values()), "facts": facts, "facts_from": facts_from})


__all__ = ["HostRoutes"]
