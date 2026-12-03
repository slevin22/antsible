"""Web routes for the artifact store: each project's versioned files, uploading one, removing
one, and finding a file to download. Viewing and downloading need ``view`` on the project;
uploading and removing need ``edit``, since runs of the project read what is kept.
"""

# =============================================================================
# Imports
# =============================================================================

import threading

from http    import HTTPStatus
from pathlib import Path
from typing  import Any

from ansible_log_viewer.access        import Thing
from ansible_log_viewer.activity      import who
from ansible_log_viewer.artifacts     import ArtifactProblem, ArtifactStore, Readable
from ansible_log_viewer.auth.identity import Identity
from ansible_log_viewer.auth_routes   import Reply, problem
from ansible_log_viewer.config.model  import Organization, Project
from ansible_log_viewer.org_routes    import NOT_FOUND, OrgRoutes


# =============================================================================
# Core Logic
# =============================================================================

UPLOADS_AT_ONCE = 3


class ArtifactRoutes:
    """Answers artifact requests; the server only passes them on."""

    def __init__(self, orgs: OrgRoutes, store: ArtifactStore) -> None:
        self.orgs  = orgs
        self.store = store
        # A few uploads at once, so slow ones cannot take every thread or fill the disk.
        self._uploads = threading.BoundedSemaphore(UPLOADS_AT_ONCE)

    def _project(self, person: Identity | None, slug: str, project_slug: str,
                 action: str) -> tuple[Organization, Project] | None:
        organization = self.orgs.watcher.config.organizations.get(slug)
        if organization is None or not any(org.slug == slug
                                           for org in self.orgs.organizations_for(person)):
            return None
        project = organization.projects.get(project_slug)
        if project is None or not self.orgs.allows(organization, person, action,
                                                   Thing("project", project.name)):
            return None
        return organization, project

    def artifacts_of(self, person: Identity | None, slug: str) -> Reply:
        """Every project a person may see, with its artifacts and their versions."""
        organization = self.orgs.watcher.config.organizations.get(slug)
        if organization is None or not any(org.slug == slug
                                           for org in self.orgs.organizations_for(person)):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        listed = []
        for project in sorted(organization.projects.values(), key=lambda item: item.name.lower()):
            thing = Thing("project", project.name)
            if not self.orgs.allows(organization, person, "project.view", thing):
                continue
            listed.append({"slug": project.slug, "name": project.name,
                           "artifacts": self.store.library(organization.slug, project.slug),
                           "can_upload": self.orgs.allows(organization, person,
                                                          "artifact.upload", thing)})
        return Reply({"projects": listed})

    def file(self, person: Identity | None, slug: str, project_slug: str, name: str,
             version: str) -> tuple[Path, str] | None:
        """The file of one version, and the name to download it as, if the person may."""
        found = self._project(person, slug, project_slug, "project.view")
        kept  = self.store.file_of(slug, project_slug, name, version) if found else None
        return (kept[0], kept[1]["file"]) if kept else None

    def upload(self, person: Identity | None, query: dict[str, str], stream: Readable,
               length: int) -> Reply:
        """Keep an uploaded file as a new version of a project's artifact."""
        slug, project_slug = query.get("org", ""), query.get("project", "")
        found = self._project(person, slug, project_slug, "artifact.upload")
        if found is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        organization, project = found
        if not self._uploads.acquire(blocking=False):
            return problem("Other uploads are still arriving; try again in a moment.",
                           HTTPStatus.SERVICE_UNAVAILABLE)
        try:
            meta = self.store.save(organization.slug, project.slug, query.get("name", ""),
                                   query.get("version", ""), query.get("file", ""), stream,
                                   length, who(person), query.get("note", ""))
        except ArtifactProblem as error:
            return problem(str(error), HTTPStatus.UNPROCESSABLE_ENTITY)
        finally:
            self._uploads.release()
        self.orgs.activity.record(organization.slug, who(person), "artifact.upload",
                                  thing=f"project:{project.name}",
                                  detail=f"{meta['name']} {meta['version']} {meta['sha256']}")
        return Reply(meta, HTTPStatus.CREATED)

    def delete(self, person: Identity | None, _signed_in_for: float | None,
               body: dict[str, Any]) -> Reply:
        """Remove one version."""
        slug, project_slug = body.get("org"), body.get("project")
        name, version = body.get("name"), body.get("version")
        if not all(isinstance(value, str) for value in (slug, project_slug, name, version)):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        found = self._project(person, str(slug), str(project_slug), "artifact.upload")
        if found is None or not self.store.delete(str(slug), str(project_slug), str(name),
                                                  str(version)):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        self.orgs.activity.record(str(slug), who(person), "artifact.delete",
                                  thing=f"project:{found[1].name}", detail=f"{name} {version}")
        return Reply({"deleted": f"{name} {version}"})
