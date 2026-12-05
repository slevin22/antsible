"""Web routes for People: an organization's members and teams, its grants, and who can do what.

The grid has a row for each person rule and team, a column for the organization as a whole and
for each project, and in each cell the level held and the grants that give it.
"""

# =============================================================================
# Imports
# =============================================================================

from http   import HTTPStatus
from typing import Any

from antsible.access        import WHOLE_ORGANIZATION, Thing, explain, is_member
from antsible.auth.identity import RULE, Identity
from antsible.routes.auth   import Reply, problem
from antsible.config.model  import Grant, Organization
from antsible.routes.orgs   import NOT_FOUND, OrgRoutes


# =============================================================================
# Helpers
# =============================================================================

def _grant_view(grant: Grant) -> dict[str, Any]:
    return {"to": grant.to, "can": grant.level, "on": list(grant.targets),
            "file": grant.file, "line": grant.line}


def _label(identity: str, names: dict[str, str]) -> str:
    """How a suggested identity reads: "Pat (local account)", "sam (pam)", "ldap:@ops"."""
    method, _, name = identity.partition(":")
    if method == "local":
        return f"{names.get(name) or name} (local account)"
    return identity if name.startswith("@") else f"{name} ({method})"


def _known_of(organization: Organization, person: Identity | None,
              accounts: Any) -> list[dict[str, str]]:
    """The identities worth suggesting when someone names a person: the enabled local accounts
    the organization admits (by its member rules, wildcards included, as access does), the
    people its members, teams and grants name outright, and the person asking. Never anything
    but the id and a name to show."""
    names: dict[str, str] = {}
    found: list[str]      = []
    me = ([f"{person.method}:{person.username}"]
          if person is not None and person.scope is None else [])
    for account in accounts.accounts() if accounts is not None else ():
        if not account.disabled and is_member(organization, Identity("local", account.username)):
            found.append(f"local:{account.username}")
            names[account.username] = account.name
    named = [*organization.members, *(rule for rules in organization.teams.values()
                                      for rule in rules),
             *(grant.to for grant in organization.grants)]
    found = [*me, *found, *named]
    found = [rule for rule in found
             if (match := RULE.match(rule)) is not None and match["name"] != "*"]
    if accounts is not None:
        for rule in found:
            method, _, name = rule.partition(":")
            if method == "local" and name not in names and (account := accounts.get(name)) \
                    and not account.disabled:
                names[name] = account.name
    # A disabled account named in a rule stays out: nothing of it is suggested, not even its id.
    off = {account.username for account in accounts.accounts() if account.disabled} \
        if accounts is not None else set()
    return [{"id": rule, "label": _label(rule, names)} for rule in dict.fromkeys(found)
            if rule.partition(":")[0] != "local" or rule.partition(":")[2] not in off]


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
            "known": _known_of(organization, person, getattr(self.orgs.auth, "accounts", None)),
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
