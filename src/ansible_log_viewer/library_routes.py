"""Web routes for an organization's library: its collections with how each install went and
which projects use them, Galaxy searches, and starting installs.

Viewing needs ``view`` on the organization and installing needs ``edit``, since installed code
runs in every project that ticks it. What the library holds is changed by editing library.yml,
through the config editor, like any other file.
"""

# =============================================================================
# Imports
# =============================================================================

from dataclasses import asdict
from http        import HTTPStatus
from typing      import Any

from ansible_log_viewer.access        import WHOLE_ORGANIZATION
from ansible_log_viewer.activity      import who
from ansible_log_viewer.auth.identity import Identity
from ansible_log_viewer.auth_routes   import Reply, problem
from ansible_log_viewer.config.model  import Organization
from ansible_log_viewer.library       import InstallRules, Library
from ansible_log_viewer.org_routes    import NOT_FOUND, OrgRoutes


# =============================================================================
# Constants
# =============================================================================

LIBRARY_FILE = "orgs/{org}/library.yml"


# =============================================================================
# Core Logic
# =============================================================================

class LibraryRoutes:
    """Answers library requests; the server only passes them on."""

    def __init__(self, orgs: OrgRoutes, library: Library) -> None:
        self.orgs    = orgs
        self.library = library

    def _found(self, person: Identity | None, slug: str, action: str) -> Organization | None:
        organization = self.orgs.member_of(person, slug)
        if organization is None:
            return None
        if not self.orgs.allows(organization, person, action, WHOLE_ORGANIZATION):
            return None
        return organization

    def _can_edit(self, organization: Organization, person: Identity | None) -> bool:
        return self.orgs.is_admin(person) or self.orgs.allows(
            organization, person, "library.install", WHOLE_ORGANIZATION)

    def library_of(self, person: Identity | None, slug: str) -> Reply:
        """The organization's collections, each with its install and the projects using it."""
        organization = self._found(person, slug, "library.view")
        if organization is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        projects = sorted(organization.projects.values(), key=lambda item: item.name.lower())
        return Reply({
            "file"       : LIBRARY_FILE.format(org=organization.slug),
            "can_edit"   : self._can_edit(organization, person),
            "signed_only": organization.signed_only,
            "keyring"    : bool(self.orgs.watcher.config.instance.galaxy_keyring),
            "collections": [
                {"name": name, "version": version,
                 "status": asdict(self.library.status(organization.slug, name, version)),
                 "projects": [{"slug": project.slug, "name": project.name}
                              for project in projects if name in project.collections]}
                for name, version in sorted(organization.library.items())],
        })

    def search(self, person: Identity | None, slug: str, query: str) -> Reply:
        """Galaxy's collections matching a query."""
        if self._found(person, slug, "library.view") is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        results, error = self.library.search(query)
        return Reply({"results": results, "error": error})

    def install(self, person: Identity | None, _signed_in_for: float | None,
                body: dict[str, Any]) -> Reply:
        """Start installing one library collection at the version library.yml names."""
        slug, name = body.get("org"), body.get("name")
        if not isinstance(slug, str) or not isinstance(name, str):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        organization = self._found(person, slug, "library.view")
        if organization is None or not self._can_edit(organization, person):
            if organization is not None:
                self.orgs.activity.record(slug, who(person), "refused", thing=f"collection:{name}")
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        version = organization.library.get(name)
        if version is None:
            return problem("That collection is not in the library. Add it first.",
                           HTTPStatus.NOT_FOUND)
        rules   = InstallRules(organization.signed_only,
                               self.orgs.watcher.config.instance.galaxy_keyring)
        started = self.library.install(organization.slug, name, version, rules)
        if started:
            self.orgs.activity.record(organization.slug, who(person), "library.install",
                                      thing=f"collection:{name}", detail=version)
        return Reply({"started": started}, HTTPStatus.ACCEPTED if started else HTTPStatus.OK)
