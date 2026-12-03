"""Decide what a person may do in an organization.

Every request that touches an organization's data goes through ``can``. It refuses by
default: a person must be a member of the organization, and a grant must give them at least
the level asked for on that object. Nothing here reaches across organizations.
"""

# =============================================================================
# Imports
# =============================================================================

from dataclasses import dataclass

from antsible.auth.identity import Identity, rule_matches
from antsible.config.model  import EVERYONE, LEVELS, Config, Grant, Organization


# =============================================================================
# Constants
# =============================================================================

NO_LEVEL = -1

# Every action Antsible checks, and the access level that grants it today. Checks name the
# action, never a level, so that roles (named sets of actions, given on a scope) can replace
# levels later without touching the places that check.
ACTIONS = {
    "organization.view": "view",
    "run.view"         : "view",
    "run.cancel"       : "run",
    "run.delete"       : "edit",
    "config.view"      : "view",
    "config.edit"      : "edit",
    "activity.view"    : "admin",
    "credential.view"  : "view",
    "credential.set"   : "edit",
    "credential.remove": "edit",
    "project.view"     : "view",
    "project.sync"     : "run",
    "template.view"    : "view",
    "template.launch"  : "run",
    "workflow.view"    : "view",
    "workflow.launch"  : "run",
    "schedule.view"    : "view",
    "people.view"      : "view",
    "library.view"     : "view",
    "library.install"  : "admin",
    "inventory.view"   : "view",
    "inventory.sync"   : "run",
    "artifact.upload"  : "edit",
    "credential.use"   : "use",
    "inventory.use"    : "use",
    "organization.admin": "admin",
}

# The plural each kind is granted by, as in ``can: view, on: templates``.
PLURALS = {"project": "projects", "template": "templates", "workflow": "workflows",
           "schedule": "schedules", "inventory": "inventories", "credential": "credentials"}


# =============================================================================
# Types
# =============================================================================

@dataclass(frozen=True)
class Thing:
    """Something in an organization that access can be granted on.

    ``kind`` is ``organization`` for the organization as a whole (its people, grants and runs
    started outside any project), which only ``all`` covers.
    """

    kind   : str
    name   : str        = ""
    project: str | None = None

    def target_names(self) -> frozenset[str]:
        """Every grant target that covers this thing."""
        names = {"all"}
        if self.kind in PLURALS:
            names.add(PLURALS[self.kind])
        if self.kind == "project":
            names.add(f"project:{self.name}")
        elif self.project is not None:
            # Everything in a project is covered by grants on that project, or on all projects.
            names |= {"projects", f"project:{self.project}",
                      f"{self.kind}:{self.project}/{self.name}"}
        elif self.kind in ("inventory", "credential"):
            names.add(f"{self.kind}:{self.name}")
        return frozenset(names)


WHOLE_ORGANIZATION = Thing("organization")


# =============================================================================
# Helpers
# =============================================================================

def _rule_covers(rule: str, identity: Identity) -> bool:
    return rule == EVERYONE or rule_matches(rule, identity)


def _principal_covers(organization: Organization, principal: str, identity: Identity) -> bool:
    if principal.startswith("team:"):
        rules = organization.teams.get(principal.removeprefix("team:"), ())
        return any(_rule_covers(rule, identity) for rule in rules)
    return _rule_covers(principal, identity)


# =============================================================================
# Core Logic
# =============================================================================

def is_named(organization: Organization, principals: tuple[str, ...],
             identity: Identity | None) -> bool:
    """Whether a person is one of ``principals``: a person or group rule, a team, everyone."""
    return identity is not None and any(_principal_covers(organization, principal, identity)
                                        for principal in principals)


def is_member(organization: Organization, identity: Identity | None) -> bool:
    """Whether a person may enter an organization at all. Team members count as members."""
    if identity is None:
        return False
    in_teams = (rule for team in organization.teams.values() for rule in team)
    rules    = [*organization.members, *in_teams]
    return any(_rule_covers(rule, identity) for rule in rules)


def level_on(organization: Organization, identity: Identity | None, thing: Thing) -> int:
    """Return the highest level a person holds on a thing, as an index into ``LEVELS``. Through
    an API token, never more than the token allows."""
    if identity is None or not is_member(organization, identity):
        return NO_LEVEL
    targets = thing.target_names()
    held = max((LEVELS.index(grant.level) for grant in organization.grants
                if targets.intersection(grant.targets)
                and _principal_covers(organization, grant.to, identity)),
               default=NO_LEVEL)
    return held if identity.scope is None else min(held, _token_cap(organization, identity,
                                                                    thing))


def _token_cap(organization: Organization, identity: Identity, thing: Thing) -> int:
    """The most a token lets its person hold on a thing: nothing outside its organization; its
    level on the templates it names (and on everything, when it names none); viewing on the
    rest."""
    scope = identity.scope
    if scope is None:
        return len(LEVELS) - 1
    if scope.organization != organization.slug:
        return NO_LEVEL
    if scope.templates and not (thing.kind == "template"
                                and f"{thing.project}/{thing.name}" in scope.templates):
        return min(LEVELS.index(scope.level), LEVELS.index("view"))
    return LEVELS.index(scope.level)


def highest_level(organization: Organization, identity: Identity | None) -> str | None:
    """The highest level any grant gives a person in an organization: the most a token of
    theirs may carry there."""
    if identity is None or not is_member(organization, identity):
        return None
    found = [LEVELS.index(grant.level) for grant in organization.grants
             if _principal_covers(organization, grant.to, identity)]
    return LEVELS[max(found)] if found else None


def can(organization: Organization, identity: Identity | None, level: str, thing: Thing) -> bool:
    """Whether a person holds at least ``level`` on a thing in an organization."""
    return level_on(organization, identity, thing) >= LEVELS.index(level)


def may(organization: Organization, identity: Identity | None, action: str, thing: Thing) -> bool:
    """Whether a person may take ``action`` (a name in ``ACTIONS``) on a thing."""
    return can(organization, identity, ACTIONS[action], thing)


def explain(organization: Organization, principal: str, thing: Thing,
            ) -> tuple[str | None, list[Grant]]:
    """What a principal (a person rule, ``team:name`` or ``everyone``) holds on a thing, and the
    grants that give it: its own, its teams' (for a person rule), and everyone's."""
    teams = {f"team:{name}" for name, rules in organization.teams.items() if principal in rules}
    holders = {principal, EVERYONE, *teams}
    targets = thing.target_names()
    found = [grant for grant in organization.grants
             if grant.to in holders and targets.intersection(grant.targets)]
    if not found:
        return None, []
    best = max(LEVELS.index(grant.level) for grant in found)
    return LEVELS[best], found


def organizations_for(config: Config, identity: Identity | None) -> list[Organization]:
    """The organizations a person may enter, in name order."""
    return sorted((organization for organization in config.organizations.values()
                   if is_member(organization, identity)),
                  key=lambda organization: organization.name.lower())
