"""API tokens in Profile: a person's own, made and revoked by them (server administrators see
and may revoke every one). Making one needs a recent sign-in, is never done with a token, and
is written to the organization's activity log, as is revoking one."""

# =============================================================================
# Imports
# =============================================================================

import re

from http   import HTTPStatus
from typing import Any

from antsible.access             import highest_level
from antsible.activity           import who
from antsible.auth.identity      import Identity
from antsible.auth.tokens        import MAX_DAYS, TokenStore
from antsible.routes.auth        import Reply, problem
from antsible.config.model       import LEVELS
from antsible.routes.credentials import RECENT_SIGN_IN_SECONDS
from antsible.routes.launch      import thing_of
from antsible.routes.orgs        import NOT_FOUND, OrgRoutes


# =============================================================================
# Constants
# =============================================================================

NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.-]{0,59}$")
SIGN_IN_AGAIN = "Sign in again to make a token; your sign-in is more than 15 minutes old."


# =============================================================================
# Core logic
# =============================================================================

class TokenRoutes:
    """Answers Profile's token requests."""

    def __init__(self, orgs: OrgRoutes, store: TokenStore) -> None:
        self.orgs  = orgs
        self.store = store

    def tokens_of(self, person: Identity | None) -> Reply:
        """The person's tokens; every token, for server administrators."""
        if person is None or person.scope is not None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        admin = self.orgs.is_admin(person)
        found = self.store.every() if admin else self.store.of(person)
        return Reply({"tokens": [token.view() for token in found], "admin": admin,
                      "max_days": MAX_DAYS})

    def create(self, person: Identity | None, signed_in_for: float | None,
               body: dict[str, Any]) -> Reply:
        """A new token; its secret is in this reply and nowhere else."""
        if person is None or person.scope is not None or not self.orgs.requires_sign_in(person):
            return problem("Tokens are made by a signed-in person, on a server that asks people "
                           "to sign in.", HTTPStatus.FORBIDDEN)
        if signed_in_for is None or signed_in_for > RECENT_SIGN_IN_SECONDS:
            return Reply({"error": SIGN_IN_AGAIN, "sign_in_again": True}, HTTPStatus.FORBIDDEN)
        # A token never acts through a group (they cannot be asked again without the person),
        # so what it may carry is what the person holds as themselves.
        through_groups = self.orgs.member_of(person, body.get("org", ""))
        person = Identity(person.method, person.username)
        organization = self.orgs.member_of(person, body.get("org", ""))
        name, level, days = body.get("name"), body.get("level"), body.get("days")
        if organization is None and through_groups is not None:
            return problem("A token cannot act through a group, and you belong here only "
                           "through one.", HTTPStatus.UNPROCESSABLE_ENTITY)
        if organization is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        if not isinstance(name, str) or not NAME.match(name.strip()):
            return problem("Name it with letters, digits, spaces, dots, dashes or _.",
                           HTTPStatus.UNPROCESSABLE_ENTITY)
        own = "admin" if self.orgs.is_admin(person) else highest_level(organization, person)
        if level not in LEVELS or own is None or LEVELS.index(level) > LEVELS.index(own):
            return problem(f"A token may carry at most your own level here ({own or 'none'}).",
                           HTTPStatus.UNPROCESSABLE_ENTITY)
        if not isinstance(days, int) or isinstance(days, bool) or not 1 <= days <= MAX_DAYS:
            return problem(f"It expires in 1 to {MAX_DAYS} days.", HTTPStatus.UNPROCESSABLE_ENTITY)
        # Templates as "project/template" folder names; kept by name, as grants name them.
        templates = []
        for wanted in body.get("templates") or []:
            project_slug, _, template_slug = str(wanted).partition("/")
            project  = organization.projects.get(project_slug)
            template = project.templates.get(template_slug) if project else None
            if project is None or template is None or not self.orgs.allows(
                    organization, person, "template.view", thing_of(project, template)):
                return problem(f"There is no template “{wanted}” here.",
                               HTTPStatus.UNPROCESSABLE_ENTITY)
            templates.append(f"{project.name}/{template.name}")
        try:
            token, secret = self.store.create(person, name.strip(), organization.slug, level,
                                              templates, days)
        except ValueError as full:
            return problem(str(full), HTTPStatus.CONFLICT)
        self.orgs.activity.record(organization.slug, who(person), "token.create",
                                  thing=f"token:{token.name}",
                                  detail=f"{level}, {days} days"
                                         + (f", only {', '.join(templates)}" if templates else ""))
        return Reply({"token": token.view(), "secret": secret}, HTTPStatus.CREATED)

    def revoke(self, person: Identity | None, _age: float | None, body: dict[str, Any]) -> Reply:
        """Remove one of the person's tokens (any, for server administrators)."""
        if person is None or person.scope is not None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        wanted = body.get("id")
        mine   = {token.id for token in (self.store.every() if self.orgs.is_admin(person)
                                         else self.store.of(person))}
        if not isinstance(wanted, str) or wanted not in mine:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        token = self.store.revoke(wanted)
        if token is not None:
            self.orgs.activity.record(token.organization, who(person), "token.revoke",
                                      thing=f"token:{token.name}",
                                      detail=f"of {token.method}:{token.username}")
        return Reply({"revoked": wanted})


__all__ = ["TokenRoutes"]
