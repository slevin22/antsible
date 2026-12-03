"""Who is paused after values that matched secrets, and letting them go on: for the
organization's administrators (and server administrators)."""

# =============================================================================
# Imports
# =============================================================================

from http   import HTTPStatus
from typing import Any

from ansible_log_viewer.access        import WHOLE_ORGANIZATION
from ansible_log_viewer.activity      import who
from ansible_log_viewer.auth.identity import Identity
from ansible_log_viewer.auth_routes   import Reply, problem
from ansible_log_viewer.org_routes    import NOT_FOUND, OrgRoutes
from ansible_log_viewer.probes        import ProbeGuard


# =============================================================================
# Core logic
# =============================================================================

class ProbeRoutes:
    """Answers the People page's questions about paused people."""

    def __init__(self, orgs: OrgRoutes, guard: ProbeGuard) -> None:
        self.orgs  = orgs
        self.guard = guard

    def _admin_of(self, person: Identity | None, slug: Any) -> str | None:
        organization = self.orgs.member_of(person, slug) if isinstance(slug, str) else None
        if organization is None or not (self.orgs.is_admin(person) or self.orgs.allows(
                organization, person, "organization.admin", WHOLE_ORGANIZATION)):
            return None
        return organization.slug

    def paused_of(self, person: Identity | None, slug: str) -> Reply:
        """The people whose launches and inventory changes are paused here."""
        found = self._admin_of(person, slug)
        if found is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        return Reply({"paused": self.guard.paused(found)})

    def release(self, person: Identity | None, _age: float | None, body: dict[str, Any]) -> Reply:
        """Let a paused person go on."""
        found = self._admin_of(person, body.get("org"))
        wanted = body.get("person")
        if found is None or not isinstance(wanted, str):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        if not self.guard.release(found, wanted, who(person)):
            return problem("They are not paused.", HTTPStatus.CONFLICT)
        return Reply({"released": wanted})


__all__ = ["ProbeRoutes"]
