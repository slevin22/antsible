"""An organization's SSH host keys: the hosts its runs have met, and forgetting one whose key
changed for a good reason (see known_hosts.py)."""

# =============================================================================
# Imports
# =============================================================================

from http   import HTTPStatus
from typing import Any

from antsible.access         import WHOLE_ORGANIZATION
from antsible.activity       import who
from antsible.auth.identity  import Identity
from antsible.known_hosts    import KnownHosts
from antsible.routes.auth    import Reply, problem
from antsible.routes.orgs    import NOT_FOUND, OrgRoutes


# =============================================================================
# Core Logic
# =============================================================================

class KnownHostRoutes:
    """Answers the known-hosts requests; the server only passes them on."""

    def __init__(self, orgs: OrgRoutes, known: KnownHosts) -> None:
        self.orgs  = orgs
        self.known = known

    def hosts_of(self, person: Identity | None, slug: str) -> Reply:
        """The hosts an organization's runs have recorded, with each key's fingerprint, and
        whether this person may forget one."""
        organization = self.orgs.member_of(person, slug)
        if organization is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        return Reply({"hosts": self.known.entries(slug),
                      "can_forget": self.orgs.allows(organization, person, "organization.admin",
                                                     WHOLE_ORGANIZATION)})

    def forget(self, person: Identity | None, _age: float | None, body: dict[str, Any]) -> Reply:
        """Forget a host's recorded keys, so the next run records the key it meets: for a host
        whose key changed for a good reason. Its organization's administrators only, since it
        lets a new key in."""
        slug = body.get("org", "")
        host = body.get("host", "")
        organization = self.orgs.member_of(person, slug) if isinstance(slug, str) else None
        if organization is None or not isinstance(host, str) or not host.strip():
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        if not self.orgs.allows(organization, person, "organization.admin", WHOLE_ORGANIZATION):
            return problem("Only the organization's administrators may forget a host's key.",
                           HTTPStatus.FORBIDDEN)
        removed = self.known.forget(slug, host.strip())
        if removed:
            self.orgs.activity.record(slug, who(person), "known_host.forgotten",
                                      thing=f"host:{host.strip()}",
                                      detail=f"{removed} key(s); the next run records its key")
        return Reply({"removed": removed})
