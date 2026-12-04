"""Web routes for People: an organization's members and teams, its grants, and who can do what.

The grid has a row for each person rule and team, a column for the organization as a whole and
for each project, and in each cell the level held and the grants that give it.
"""

# =============================================================================
# Imports
# =============================================================================

from http   import HTTPStatus
from typing import Any

from antsible.access        import WHOLE_ORGANIZATION, Thing, explain
from antsible.auth.identity import Identity
from antsible.routes.auth   import Reply, problem
from antsible.config.model  import Grant
from antsible.routes.orgs   import NOT_FOUND, OrgRoutes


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
        organization = self.orgs.member_of(person, slug)
        if organization is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        if not self.orgs.allows(organization, person, "people.view", WHOLE_ORGANIZATION):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        principals = [*dict.fromkeys([*organization.members,
                                      *(rule for rules in organization.teams.values()
                                        for rule in rules)]),
                      *(f"team:{name}" for name in organization.teams)]
        # Everyone a grant names gets a row, a member or not (a grant to a person who is not
        # a member is saved, and still worth seeing).
        principals = list(dict.fromkeys([*principals,
                                         *(grant.to for grant in organization.grants)]))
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
            "targets": ["all", "projects", "templates", "workflows", "schedules", "credentials",
                        *(f"project:{project.name}" for project in projects),
                        *(f"credential:{name}" for name in organization.credentials)],
            "members": list(organization.members),
            # Who looks after the whole instance (they hold every right here), for the page
            # to show beside the grants.
            "instance_admins": list(self.orgs.auth.settings["access"].get("admins", [])),
            "teams": {name: list(rules) for name, rules in organization.teams.items()},
            "grants": [_grant_view(grant) for grant in organization.grants],
            "columns": [{"key": key, "name": name} for key, name, _ in columns],
            "grid": grid,
            "can_edit": self.orgs.is_admin(person) or self.orgs.allows(
                organization, person, "config.edit", WHOLE_ORGANIZATION),
        })
