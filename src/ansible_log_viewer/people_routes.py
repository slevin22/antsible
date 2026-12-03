"""Web routes for People: an organization's members and teams, its grants, and who can do what.

The grid has a row for each person rule and team, a column for the organization as a whole and
for each project, and in each cell the level held and the grants that give it.
"""

# =============================================================================
# Imports
# =============================================================================

from http   import HTTPStatus
from typing import Any

from ansible_log_viewer.access        import WHOLE_ORGANIZATION, Thing, explain
from ansible_log_viewer.auth.identity import Identity
from ansible_log_viewer.auth_routes   import Reply, problem
from ansible_log_viewer.config.model  import EVERYONE, Grant
from ansible_log_viewer.org_routes    import NOT_FOUND, OrgRoutes


# =============================================================================
# Helpers
# =============================================================================

def _grant_view(grant: Grant) -> dict[str, Any]:
    return {"to": grant.to, "can": grant.level, "on": list(grant.targets),
            "file": grant.file, "line": grant.line}


# =============================================================================
# Core Logic
# =============================================================================

class PeopleRoutes:
    """Answers People requests; the server only passes them on."""

    def __init__(self, orgs: OrgRoutes) -> None:
        self.orgs = orgs

    def people_of(self, person: Identity | None, slug: str) -> Reply:
        """Members, teams, grants and the who-can-do-what grid of an organization."""
        organization = self.orgs.watcher.config.organizations.get(slug)
        if organization is None or not any(org.slug == slug
                                           for org in self.orgs.organizations_for(person)):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        if not self.orgs.allows(organization, person, "people.view", WHOLE_ORGANIZATION):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        principals = [*dict.fromkeys([*organization.members,
                                      *(rule for rules in organization.teams.values()
                                        for rule in rules)]),
                      *(f"team:{name}" for name in organization.teams)]
        if EVERYONE not in principals and any(grant.to == EVERYONE
                                              for grant in organization.grants):
            principals.append(EVERYONE)
        projects = sorted(organization.projects.values(), key=lambda item: item.name.lower())
        columns  = [("organization", "The organization", WHOLE_ORGANIZATION)] + [
            (project.slug, project.name, Thing("project", project.name)) for project in projects]
        grid = []
        for principal in principals:
            cells = {}
            for key, _, thing in columns:
                level, grants = explain(organization, principal, thing)
                cells[key] = {"level": level, "grants": [_grant_view(grant) for grant in grants]}
            grid.append({"principal": principal, "cells": cells})
        return Reply({
            "name": organization.name, "description": organization.description,
            "accent": organization.accent,
            "file": organization.file,
            "targets": ["all", "projects", "templates", "workflows", "schedules", "keys",
                        *(f"project:{project.name}" for project in projects),
                        *(f"key:{name}" for name in organization.keys)],
            "members": list(organization.members),
            "teams": {name: list(rules) for name, rules in organization.teams.items()},
            "grants": [_grant_view(grant) for grant in organization.grants],
            "columns": [{"key": key, "name": name} for key, name, _ in columns],
            "grid": grid,
            "can_edit": self.orgs.is_admin(person) or self.orgs.allows(
                organization, person, "config.edit", WHOLE_ORGANIZATION),
        })
