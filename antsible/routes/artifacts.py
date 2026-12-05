"""Web routes for the artifact store: each project's versioned files, uploading one, removing
one, and finding a file to download. Viewing and downloading need ``view`` on the project;
uploading and removing need ``edit``, since runs of the project read what is kept.
"""

# =============================================================================
# Imports
# =============================================================================

import re
import threading

from http    import HTTPStatus
from pathlib import Path
from typing  import Any

from antsible.access        import WHOLE_ORGANIZATION, Thing
from antsible.activity      import who
from antsible.artifacts     import PUBLIC, ArtifactProblem, ArtifactStore, Readable
from antsible.auth.identity import Identity
from antsible.routes.auth   import Reply, problem
from antsible.config.model  import Organization, Project
from antsible.projects      import ProjectFiles, within
from antsible.routes.orgs   import NOT_FOUND, OrgRoutes


# =============================================================================
# Core Logic
# =============================================================================

UPLOADS_AT_ONCE = 3
# How much of a template's playbook is read for the artifacts it names.
PLAYBOOK_READ   = 1024 * 1024
# lookup('antsible_artifact', 'name') or lookup('antsible_artifact', 'name', version='1.2.0').
LOOKUP = re.compile(r"""antsible_artifact['"]\s*,\s*['"]([A-Za-z0-9][A-Za-z0-9._-]{0,99})['"]"""
                    r"""(?:\s*,\s*version\s*=\s*['"]([0-9A-Za-z][0-9A-Za-z.+_-]{0,63})['"])?""")


class ArtifactRoutes:
    """Answers artifact requests; the server only passes them on."""

    def __init__(self, orgs: OrgRoutes, store: ArtifactStore,
                 files: ProjectFiles | None = None) -> None:
        self.orgs  = orgs
        self.store = store
        self.files = files
        # A few uploads at once, so slow ones cannot take every thread or fill the disk.
        self._uploads = threading.BoundedSemaphore(UPLOADS_AT_ONCE)

    def _project(self, person: Identity | None, slug: str, project_slug: str,
                 action: str) -> tuple[Organization, str] | None:
        """The organization and what the activity log calls the place (``project:<name>``, or
        ``public`` for the public artifacts), if the person may do ``action`` there. Public
        artifacts are seen by every member; changing them needs the action on the whole
        organization."""
        organization = self.orgs.member_of(person, slug)
        if organization is None:
            return None
        if project_slug == PUBLIC:
            if action != "project.view" and not self.orgs.allows(organization, person, action,
                                                                  WHOLE_ORGANIZATION):
                return None
            return organization, "public"
        project = organization.projects.get(project_slug)
        if project is None or not self.orgs.allows(organization, person, action,
                                                   Thing("project", project.name)):
            return None
        return organization, f"project:{project.name}"

    def artifacts_of(self, person: Identity | None, slug: str) -> Reply:
        """Every project a person may see, with its artifacts and their versions."""
        organization = self.orgs.member_of(person, slug)
        if organization is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        listed = []
        for project in sorted(organization.projects.values(), key=lambda item: item.name.lower()):
            thing = Thing("project", project.name)
            if not self.orgs.allows(organization, person, "project.view", thing):
                continue
            artifacts = self.store.library(organization.slug, project.slug)
            self._add_users(organization, project, artifacts)
            listed.append({"slug": project.slug, "name": project.name,
                           "artifacts": artifacts,
                           "can_upload": self.orgs.allows(organization, person,
                                                          "artifact.upload", thing)})
        public = {"artifacts": self.store.library(organization.slug, PUBLIC),
                  "can_upload": self.orgs.allows(organization, person, "artifact.upload",
                                                 WHOLE_ORGANIZATION)}
        return Reply({"projects": listed, "public": public})

    def _named_in_playbook(self, organization: Organization, project: Project,
                           template_slug: str) -> list[tuple[str, str]]:
        """The artifacts a template's playbook reads with antsible_artifact: (name, version),
        the version empty where it asks for the newest. Its own file only, not the roles or
        files it includes."""
        template = project.templates.get(template_slug)
        if self.files is None or template is None \
                or template.repository not in project.repositories:
            return []
        root = self.files.files_of(organization.slug, project, template.repository)
        path = root / template.playbook
        if not within(root, path):
            return []
        try:
            with path.open("rb") as handle:
                text = handle.read(PLAYBOOK_READ).decode("utf-8", "replace")
        except OSError:
            return []
        return [(name, version) for name, version in LOOKUP.findall(text)]

    def _add_users(self, organization: Organization, project: Project,
                   artifacts: list[dict[str, Any]]) -> None:
        """Give each version ``used_by``: the templates that use it, as {slug, name, how}, how
        being ``run`` (a run of it read this version) or ``playbook`` (its playbook names it:
        this version, or the artifact with no version, which is the newest)."""
        named = {slug: self._named_in_playbook(organization, project, slug)
                 for slug in project.templates}
        for artifact in artifacts:
            newest = artifact["versions"][0]["version"] if artifact["versions"] else ""
            for version in artifact["versions"]:
                users: dict[str, str] = {slug: "run" for slug in version.get("read_by", [])
                                         if slug in project.templates}
                for slug, reads in named.items():
                    if slug not in users and any(
                            name == artifact["name"] and (asked or newest) == version["version"]
                            for name, asked in reads):
                        users[slug] = "playbook"
                ordered = sorted(users, key=lambda slug: project.templates[slug].name.lower())
                version["used_by"] = [{"slug": slug, "name": project.templates[slug].name,
                                       "how": users[slug]} for slug in ordered]

    def file(self, person: Identity | None, slug: str, project_slug: str, name: str,
             version: str) -> tuple[Path, str] | None:
        """The file of one version, and the name to download it as, if the person may."""
        found = self._project(person, slug, project_slug, "project.view")
        kept  = self.store.file_of(slug, project_slug, name, version) if found else None
        if kept:
            # A download is a read too, for the version's Last accessed.
            self.store.note_read(slug, project_slug, [(name, version)])
        return (kept[0], kept[1]["file"]) if kept else None

    def upload(self, person: Identity | None, query: dict[str, str], stream: Readable,
               length: int) -> Reply:
        """Keep an uploaded file as a new version of a project's artifact."""
        slug, project_slug = query.get("org", ""), query.get("project", "")
        found = self._project(person, slug, project_slug, "artifact.upload")
        if found is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        organization, place = found
        if not self._uploads.acquire(blocking=False):
            return problem("Other uploads are still arriving; try again in a moment.",
                           HTTPStatus.SERVICE_UNAVAILABLE)
        try:
            meta = self.store.save(organization.slug, project_slug, query.get("name", ""),
                                   query.get("version", ""), query.get("file", ""), stream,
                                   length, who(person), query.get("note", ""))
        except ArtifactProblem as error:
            return problem(str(error), HTTPStatus.UNPROCESSABLE_ENTITY)
        finally:
            self._uploads.release()
        self.orgs.activity.record(organization.slug, who(person), "artifact.upload",
                                  thing=place,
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
                                  thing=found[1], detail=f"{name} {version}")
        return Reply({"deleted": f"{name} {version}"})

    def make_public(self, person: Identity | None, _signed_in_for: float | None,
                    body: dict[str, Any]) -> Reply:
        """Copy a project's version into the public artifacts, which gives it a link. Needs to
        see the project and to upload on the whole organization, as uploading a public file
        does."""
        slug, project_slug = body.get("org"), body.get("project")
        name, version = body.get("name"), body.get("version")
        public_name   = body.get("public_name") or name
        if not all(isinstance(value, str) for value in (slug, project_slug, name, version,
                                                         public_name)) or project_slug == PUBLIC:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        source = self._project(person, str(slug), str(project_slug), "project.view")
        target = self._project(person, str(slug), PUBLIC, "artifact.upload")
        if source is None or target is None \
                or self.store.file_of(str(slug), str(project_slug), str(name),
                                      str(version)) is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        if not self._uploads.acquire(blocking=False):
            return problem("Other uploads are still arriving; try again in a moment.",
                           HTTPStatus.SERVICE_UNAVAILABLE)
        try:
            meta = self.store.copy_public(str(slug), str(project_slug), str(name), str(version),
                                          str(public_name), who(person),
                                          f"Copied from {source[1]}")
        except ArtifactProblem as error:
            return problem(str(error), HTTPStatus.UNPROCESSABLE_ENTITY)
        finally:
            self._uploads.release()
        self.orgs.activity.record(str(slug), who(person), "artifact.upload", thing="public",
                                  detail=f"{meta['name']} {meta['version']} {meta['sha256']} "
                                         f"(copied from {source[1]})")
        return Reply(meta, HTTPStatus.CREATED)

    def new_link(self, person: Identity | None, _signed_in_for: float | None,
                 body: dict[str, Any]) -> Reply:
        """Give a public version a new link; the old one stops working."""
        slug, name, version = body.get("org"), body.get("name"), body.get("version")
        if not all(isinstance(value, str) for value in (slug, name, version)):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        found = self._project(person, str(slug), PUBLIC, "artifact.upload")
        link  = self.store.new_link(str(slug), str(name), str(version)) if found else None
        if found is None or link is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        self.orgs.activity.record(str(slug), who(person), "artifact.relink", thing="public",
                                  detail=f"{name} {version}")
        return Reply({"link": link})

    def shared(self, token: str) -> tuple[Path, str] | None:
        """A public version's file by its link, for anyone who has the link, and the name to
        download it as."""
        found = self.store.by_link(token)
        if found is None:
            return None
        path, meta = found
        organization = path.parents[4].name
        self.store.note_read(organization, PUBLIC, [(meta["name"], meta["version"])])
        return path, meta["file"]
