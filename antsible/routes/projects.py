"""Web routes for projects: what each project is, how its files were last synced, the playbooks
in it, and starting a sync. Viewing needs ``view`` on the project; syncing needs ``run``, since
it changes what runs.
"""

# =============================================================================
# Imports
# =============================================================================

from http    import HTTPStatus
from pathlib import Path
from typing  import Any

from antsible.access        import Thing
from antsible.activity      import who
from antsible.auth.identity import Identity
from antsible.tags            import playbook_tags
from antsible.routes.auth   import Reply, problem
from antsible.config.model  import Organization, Project
from antsible.layouts       import adapt_commands, scan
from antsible.routes.orgs   import NOT_FOUND, OrgRoutes
from antsible.projects      import NO_FOLDER, ProjectFiles, status_view, within


# =============================================================================
# Constants
# =============================================================================

MAX_GROUP_DEPTH = 7

MAX_SHOWN_BYTES = 256 * 1024


# =============================================================================
# Helpers
# =============================================================================

def _source_view(source: dict[str, Any]) -> dict[str, Any]:
    if "path" in source:
        return {"kind": "path", "path": source["path"]}
    return {"kind": "git", "address": source["git"], "branch": source.get("branch")}


def _group_folders(base: Path, depth: int) -> list[Path]:
    """Folders under ``base`` that are groups: real folders, not links, not hidden, not a split
    item's ``.d`` folder, at most ``depth`` deep."""
    found: list[Path] = []
    if depth == 0:
        return found
    for path in base.iterdir():
        if (path.is_dir() and not path.is_symlink() and not path.name.startswith(".")
                and not path.name.endswith(".d")):
            found += [path, *_group_folders(path, depth - 1)]
    return found


# =============================================================================
# Core Logic
# =============================================================================

class ProjectRoutes:
    """Answers the project requests; the server only passes them on."""

    def __init__(self, orgs: OrgRoutes, files: ProjectFiles) -> None:
        self.orgs  = orgs
        self.files = files

    def _found(self, person: Identity | None, slug: str, action: str,
               project_slug: str | None = None) -> tuple[Organization, list[Project]] | None:
        organization = self.orgs.member_of(person, slug)
        if organization is None:
            return None
        shown = [project for project in organization.projects.values()
                 if (project_slug is None or project.slug == project_slug)
                 and self.orgs.allows(organization, person, action, Thing("project", project.name))]
        return organization, shown

    def groups_of(self, person: Identity | None, slug: str) -> Reply:
        """Every group folder of the projects a person may see, empty ones too: each project's
        templates/ and workflows/ folders, by path. Links and split items' .d folders are not
        groups."""
        found = self._found(person, slug, "project.view")
        if found is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        organization, projects = found
        root   = self.orgs.watcher.root
        listed = []
        for project in projects:
            for kind in ("templates", "workflows"):
                base = root / "orgs" / organization.slug / "projects" / project.slug / kind
                if not base.is_dir() or base.is_symlink():
                    continue
                for folder in sorted(_group_folders(base, MAX_GROUP_DEPTH)):
                    listed.append({"project": project.slug, "project_name": project.name,
                                   "kind": kind, "groups": list(folder.relative_to(base).parts)})
        return Reply({"groups": listed})

    def _view(self, organization: Organization, person: Identity | None,
              project: Project) -> dict[str, Any]:
        thing = Thing("project", project.name)
        return {
            "slug"        : project.slug,
            "name"        : project.name,
            "description" : project.description,
            "owner"       : project.owner,
            "repositories": [
                {"name": name, **_source_view(source), "layout": source.get("layout", {}),
                 "status": status_view(self.files.status(organization.slug, project, name))}
                for name, source in project.repositories.items()],
            "collections" : list(project.collections),
            "environment" : project.environment,
            "cfg_allowed" : list(project.cfg_allowed),
            "retention"   : project.retention,
            "can_sync"    : self.files.has_git(project) and self.orgs.allows(
                                organization, person, "project.sync", thing),
        }

    def projects_of(self, person: Identity | None, slug: str) -> Reply:
        """The projects a person may view in an organization."""
        found = self._found(person, slug, "project.view")
        if found is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        organization, projects = found
        listed = sorted(projects, key=lambda project: project.name.lower())
        return Reply([self._view(organization, person, project) for project in listed])

    def layout(self, person: Identity | None, slug: str, project_slug: str,
               repository: str) -> Reply:
        """How a project's repository is laid out: what a scan finds, the layout mapping that
        would use it as it is, and the moves (as Git commands) that would put it in Antsible's
        layout."""
        found = self._found(person, slug, "project.view", project_slug)
        if found is None or not found[1]:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        organization, [project] = found
        name  = repository or next(iter(project.repositories))
        roots = self.files.roots(organization.slug, project)
        root  = roots.get(name)
        if root is None or not root.is_dir():
            in_place = "path" in project.repositories.get(name, {})
            return problem(NO_FOLDER if in_place else
                           "This repository has not been fetched yet; sync the project first.",
                           HTTPStatus.CONFLICT)
        scanned = scan(root)
        return Reply({**scanned, "repository": name,
                      "current": project.repositories[name].get("layout", {}),
                      "kind": "git" if "git" in project.repositories[name] else "path",
                      "commands": adapt_commands(scanned["moves"], "antsible-layout")
                                  if scanned["moves"] else ""})

    def project(self, person: Identity | None, slug: str, project_slug: str) -> Reply:
        """One project, with the playbooks in it."""
        found = self._found(person, slug, "project.view", project_slug)
        if found is None or not found[1]:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        organization, [project] = found
        playbooks = self.files.playbooks(organization.slug, project)
        thing = Thing("project", project.name)
        return Reply({**self._view(organization, person, project),
                      "playbooks": [{"repository": book.repository, "path": book.path,
                                     "plays": list(book.plays)} for book in playbooks],
                      # Files that look like inventories, offered where one is chosen.
                      "inventory_files": self.files.inventory_files(organization.slug, project),
                      "file"     : project.file,
                      "can_edit" : self.orgs.is_admin(person) or self.orgs.allows(
                                       organization, person, "config.edit", thing),
                      "templates": [{"slug": template.slug, "name": template.name,
                                     "group": list(template.group)}
                                    for template in sorted(project.templates.values(),
                                                           key=lambda item: item.name.lower())],
                      "workflows": [{"slug": workflow.slug, "name": workflow.name,
                                     "group": list(workflow.group)}
                                    for workflow in sorted(project.workflows.values(),
                                                           key=lambda item: item.name.lower())]})

    def playbook(self, person: Identity | None, slug: str, project_slug: str, repository: str,
                 path: str) -> Reply:
        """One playbook's text and plays, and the templates that run it. Only playbooks the
        project's scan found can be read, so no request can name another file."""
        found = self._found(person, slug, "project.view", project_slug)
        if found is None or not found[1]:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        organization, [project] = found
        book = next((item for item in self.files.playbooks(organization.slug, project)
                     if item.repository == repository and item.path == path), None)
        if book is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        root = self.files.files_of(organization.slug, project, repository)
        file = root / path
        if not within(root, file):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        try:
            with file.open("rb") as handle:
                data = handle.read(MAX_SHOWN_BYTES + 1)
        except OSError:
            return problem("This playbook can no longer be read.", HTTPStatus.NOT_FOUND)
        templates = sorted(project.templates.values(), key=lambda item: item.name.lower())
        users = [{"slug": template.slug, "name": template.name} for template in templates
                 if template.playbook == path and template.repository == repository]
        return Reply({"repository": repository, "path": path, "plays": list(book.plays),
                      "text": data[:MAX_SHOWN_BYTES].decode("utf-8", "replace"),
                      "cut": len(data) > MAX_SHOWN_BYTES, "templates": users,
                      "named": len(project.repositories) > 1})

    def playbook_tags(self, person: Identity | None, slug: str, project_slug: str,
                       repository: str, path: str) -> Reply:
        """The tags a playbook offers, read from its files without an inventory, for choosing
        tags to run. ``complete`` is false when something it pulls in could not be followed."""
        found = self._found(person, slug, "project.view", project_slug)
        if found is None or not found[1]:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        organization, [project] = found
        if not any(item.repository == repository and item.path == path
                   for item in self.files.playbooks(organization.slug, project)):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        root = self.files.files_of(organization.slug, project, repository)
        return Reply(playbook_tags(root, path))

    def sync(self, person: Identity | None, _signed_in_for: float | None,
             body: dict[str, Any]) -> Reply:
        """Start fetching a project's Git repositories."""
        slug, project_slug = body.get("org"), body.get("project")
        if not isinstance(slug, str) or not isinstance(project_slug, str):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        found = self._found(person, slug, "project.sync", project_slug)
        if found is None or not found[1]:
            if found is not None:
                self.orgs.activity.record(slug, who(person), "refused",
                                          thing=f"project:{project_slug}")
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        organization, [project] = found
        if not self.files.has_git(project):
            return problem("This project's files are folders on the server; there is nothing "
                           "to sync.",
                           HTTPStatus.CONFLICT)
        started = self.files.sync(organization.slug, project)
        if started:
            self.orgs.activity.record(organization.slug, who(person), "project.sync",
                                      thing=f"project:{project.name}")
        return Reply({"started": started}, HTTPStatus.ACCEPTED if started else HTTPStatus.OK)
