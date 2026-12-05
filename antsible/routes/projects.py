"""Web routes for projects: what each project is, how its files were last synced, the playbooks
in it, and starting a sync. Viewing needs ``view`` on the project; syncing needs ``run``, since
it changes what runs.
"""

# =============================================================================
# Imports
# =============================================================================

import hashlib
import os

from http    import HTTPStatus
from pathlib import Path
from typing  import Any

from antsible.access        import Thing
from antsible.activity      import who
from antsible.auth.identity import Identity
from antsible.tags            import playbook_roles, playbook_tags
from antsible.routes.auth   import Reply, problem
from antsible.config.model  import Organization, Project
from antsible.layouts       import adapt_commands, scan
from antsible.routes.orgs   import NOT_FOUND, OrgRoutes
from antsible.projects      import NO_FOLDER, ProjectFiles, plays_of, status_view, within
from antsible.repo_files    import (MAX_README_BYTES, MAX_ROLE_FILE_BYTES, create_text,
                                    file_problem, readme_paths, readme_problem, replace_text,
                                    role_files, text_problems)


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

def _playbook_problems(file: Path, text: str) -> list[dict[str, Any]]:
    """What stops a playbook's text being saved: YAML that does not read, or YAML that is not a
    list of plays (each a mapping with hosts: or an import_playbook)."""
    problems = text_problems(file, text)
    if not problems and plays_of(text) is None:
        problems = [{"file": file.name, "line": 1,
                     "message": "A playbook is a list of plays, each with hosts: or "
                                "import_playbook:."}]
    return problems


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
        playbooks = self.files.playbooks(organization.slug, project, unreadable=True)
        thing = Thing("project", project.name)
        return Reply({**self._view(organization, person, project),
                      "playbooks": [{"repository": book.repository, "path": book.path,
                                     "plays": list(book.plays)}
                                    for book in playbooks if book.problem is None],
                      # Files meant as playbooks that do not read: shown, never offered to run.
                      "unreadable": [{"repository": book.repository, "path": book.path,
                                      "line": book.problem[0], "message": book.problem[1]}
                                     for book in playbooks if book.problem is not None],
                      # Files that look like inventories, offered where one is chosen.
                      "inventory_files": self.files.inventory_files(organization.slug, project),
                      "file"     : project.file,
                      "can_edit" : self.orgs.is_admin(person) or self.orgs.allows(
                                       organization, person, "config.edit", thing),
                      "templates": [{"slug": template.slug, "name": template.name,
                                     "group": list(template.group),
                                     "problem": self.files.playbook_problem(
                                         organization.slug, project, template.repository,
                                         template.playbook)}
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
        book = next((item for item in self.files.playbooks(organization.slug, project,
                                                           unreadable=True)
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
        text = data[:MAX_SHOWN_BYTES].decode("utf-8", "replace")
        why  = self._unwritable(organization, person, project, repository, root, file,
                                len(data) > MAX_SHOWN_BYTES)
        return Reply({"repository": repository, "path": path, "plays": list(book.plays),
                      "problems": [{"line": book.problem[0], "message": book.problem[1]}]
                                  if book.problem else [],
                      "text": text, "cut": len(data) > MAX_SHOWN_BYTES, "templates": users,
                      "named": len(project.repositories) > 1,
                      "base": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                      "writable": not why, "why": why,
                      "readme": self._readme(organization, person, project, repository, root,
                                             path),
                      "roles": self._roles(organization, project, repository, root, path)})

    # -- the roles a playbook loads -------------------------------------------

    def _roles(self, organization: Organization, project: Project, repository: str,
               root: Path, playbook: str) -> list[dict[str, Any]]:
        """The roles a playbook loads, in order: each with its folder and files in the
        repository (or none, for one that is not in it), and how many of the project's playbooks
        load it, since a change to it changes them all."""
        loaded = playbook_roles(root, playbook)
        users: dict[str, int] = {}
        for book in self.files.playbooks(organization.slug, project):
            if book.repository == repository:
                for name, folder in playbook_roles(root, book.path).items():
                    if folder is not None:
                        users[name] = users.get(name, 0) + 1
        return [{"name": name,
                 "path": str(folder.relative_to(root.resolve())) if folder is not None else None,
                 "files": role_files(root.resolve(), folder) if folder is not None else [],
                 "used_by": users.get(name, 0)}
                for name, folder in loaded.items()]

    def _role_file(self, person: Identity | None, body: dict[str, Any], writing: bool,
                   ) -> tuple[Organization, Project, Path, Path] | Reply:
        """The organization, project, repository folder and file a request names in one of the
        roles a playbook loads; only a file that role's listing gives, so no request can name
        another. ``writing`` needs the right to change the project and a folder project."""
        found = self._playbook_file_found(person, body)
        if isinstance(found, Reply):
            return found
        organization, project, root, playbook = found
        wanted = body.get("file")
        if not isinstance(wanted, str):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        listed = {item["path"]: item["editable"]
                  for folder in playbook_roles(root, playbook).values() if folder is not None
                  for item in role_files(root.resolve(), folder)}
        if wanted not in listed:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        file = root.resolve() / wanted
        if writing:
            why = self._unwritable(organization, person, project, str(body.get("repository")),
                                   root, file) or ("" if listed[wanted] else
                                                   "This file is not text Antsible edits.")
            if why:
                return problem(why.replace("playbooks", "roles"), HTTPStatus.CONFLICT)
        return organization, project, root, file

    def role_file(self, person: Identity | None, slug: str, project_slug: str, repository: str,
                  path: str, file: str) -> Reply:
        """One file of a role a playbook loads, with whether this person may change it."""
        found = self._role_file(person, {"org": slug, "project": project_slug,
                                         "repository": repository, "path": path, "file": file},
                                writing=False)
        if isinstance(found, Reply):
            return found
        organization, project, root, target = found
        try:
            with target.open("rb") as handle:
                data = handle.read(MAX_ROLE_FILE_BYTES + 1)
        except OSError:
            return problem("This file can no longer be read.", HTTPStatus.NOT_FOUND)
        text = data[:MAX_ROLE_FILE_BYTES].decode("utf-8", "replace")
        why  = self._unwritable(organization, person, project, repository, root, target,
                                len(data) > MAX_ROLE_FILE_BYTES or b"\0" in data[:8192])
        return Reply({"file": file, "text": text,
                      "base": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                      "writable": not why, "why": why.replace("playbooks", "roles")})

    def check_role_file(self, person: Identity | None, _signed_in_for: float | None,
                        body: dict[str, Any]) -> Reply:
        """Problems a role file's new text would have: YAML that does not read, for YAML."""
        text  = body.get("text")
        found = self._role_file(person, body, writing=True)
        if isinstance(found, Reply):
            return found
        if not isinstance(text, str):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        return Reply({"problems": text_problems(found[3], text), "summary": []})

    def save_role_file(self, person: Identity | None, _signed_in_for: float | None,
                       body: dict[str, Any]) -> Reply:
        """Write a file of a role a playbook loads, where the project's files are a folder on the
        server, if it has not changed since it was read; never left runnable."""
        text, base = body.get("text"), body.get("base")
        found = self._role_file(person, body, writing=True)
        if isinstance(found, Reply):
            return found
        if not isinstance(text, str) or not isinstance(base, str):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        organization, project, _root, file = found
        if len(text.encode("utf-8")) > MAX_ROLE_FILE_BYTES:
            return problem("The file is too large.", HTTPStatus.CONFLICT)
        problems = text_problems(file, text)
        if problems:
            return Reply({"error": "The file has problems; it was not saved.",
                          "problems": problems}, HTTPStatus.UNPROCESSABLE_ENTITY)
        now = file.read_text(encoding="utf-8", errors="replace")
        if hashlib.sha256(now.encode("utf-8")).hexdigest() != base:
            return problem("The file changed since it was opened; open it again.",
                           HTTPStatus.CONFLICT)
        try:
            replace_text(file, text)
        except OSError as error:
            return problem(f"The file could not be written: {error.strerror}.",
                           HTTPStatus.CONFLICT)
        self.orgs.activity.record(organization.slug, who(person), "project.file.edit",
                                  thing=f"project:{project.name}", detail=str(body.get("file")))
        return Reply({"saved": True})

    # -- a playbook's readme --------------------------------------------------

    @staticmethod
    def _readme_target(root: Path, playbook: str) -> tuple[str, str]:
        """Which readme a playbook shows: (path in the repository, kind), kind being ``own``
        (beside it, with its name), ``folder`` (its folder's README.md) or ``new`` (none yet:
        writing makes its own)."""
        own, folder = readme_paths(playbook)
        if (root / own).is_file() and not readme_problem(root, root / own):
            return own, "own"
        found = next((path for path in folder if (root / path).is_file()
                      and not readme_problem(root, root / path)), None)
        return (found, "folder") if found else (own, "new")

    def _readme(self, organization: Organization, person: Identity | None, project: Project,
                repository: str, root: Path, playbook: str) -> dict[str, Any]:
        """A playbook's readme as its page shows it, with whether this person may change it."""
        path, kind = self._readme_target(root, playbook)
        text = ""
        if kind != "new":
            try:
                with (root / path).open("rb") as handle:
                    text = handle.read(MAX_README_BYTES).decode("utf-8", "replace")
            except OSError:
                path, kind = readme_paths(playbook)[0], "new"
        why = self._readme_unwritable(organization, person, project, repository, root,
                                      root / path, kind == "new")
        return {"path": path, "kind": kind, "text": text,
                "base": hashlib.sha256(text.encode("utf-8")).hexdigest() if kind != "new" else "",
                "writable": not why, "why": why}

    def _readme_unwritable(self, organization: Organization, person: Identity | None,
                           project: Project, repository: str, root: Path, file: Path,
                           new: bool) -> str:
        """Why this person cannot write a readme here, or "": as for a playbook, and Markdown
        inside the repository, reached through no link; a new one in a folder that may be
        written."""
        if not (self.orgs.is_admin(person) or self.orgs.allows(
                organization, person, "config.edit", Thing("project", project.name))):
            return f"Changing {project.name}'s readmes needs the right to change {project.name}."
        source = project.repositories[repository]
        if "path" not in source:
            where = source.get("git", "a Git repository")
            return (f"{project.name} reads its playbooks from {where}; Antsible keeps a copy of "
                    f"it, which a sync replaces. Change the readme in the repository, then sync "
                    f"{project.name}.")
        wrong = readme_problem(root, file, new)
        if wrong:
            return wrong
        if not os.access(file.parent if new else file, os.W_OK):
            return f"This server may not write {file.parent if new else file}."
        return ""

    def _readme_file(self, person: Identity | None, body: dict[str, Any],
                     ) -> tuple[Organization, Project, Path, str] | Reply:
        """The organization, project, readme file and its kind a change names, when the person
        may change it: only the readme of a playbook the project's scan found."""
        found = self._playbook_file_found(person, body)
        if isinstance(found, Reply):
            return found
        organization, project, root, playbook = found
        path, kind = self._readme_target(root, playbook)
        file = root / path
        why  = self._readme_unwritable(organization, person, project,
                                       str(body.get("repository")), root, file, kind == "new")
        if why:
            return problem(why, HTTPStatus.CONFLICT)
        return organization, project, file, kind

    def check_readme(self, person: Identity | None, _signed_in_for: float | None,
                     body: dict[str, Any]) -> Reply:
        """Problems a readme's new text would have: only being too large."""
        text  = body.get("text")
        found = self._readme_file(person, body)
        if isinstance(found, Reply):
            return found
        if not isinstance(text, str):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        too_big = len(text.encode("utf-8")) > MAX_README_BYTES
        return Reply({"problems": [{"file": found[2].name, "line": 1,
                                    "message": "The readme is larger than 256 KiB."}]
                                  if too_big else [], "summary": []})

    def save_readme(self, person: Identity | None, _signed_in_for: float | None,
                    body: dict[str, Any]) -> Reply:
        """Write a playbook's readme, making its own beside it when it has none, where its
        project's files are a folder on the server; refused if it changed since it was read."""
        text, base = body.get("text"), body.get("base")
        found = self._readme_file(person, body)
        if isinstance(found, Reply):
            return found
        if not isinstance(text, str) or not isinstance(base, str):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        organization, project, file, kind = found
        if len(text.encode("utf-8")) > MAX_README_BYTES:
            return problem("The readme is larger than 256 KiB.", HTTPStatus.CONFLICT)
        try:
            if kind == "new":
                if base:
                    return problem("The readme changed since it was opened; open it again.",
                                   HTTPStatus.CONFLICT)
                create_text(file, text)
            else:
                now = file.read_text(encoding="utf-8", errors="replace")
                if hashlib.sha256(now.encode("utf-8")).hexdigest() != base:
                    return problem("The readme changed since it was opened; open it again.",
                                   HTTPStatus.CONFLICT)
                replace_text(file, text)
        except OSError as error:
            return problem(f"The readme could not be written: {error.strerror}.",
                           HTTPStatus.CONFLICT)
        self.orgs.activity.record(organization.slug, who(person), "project.file.edit",
                                  thing=f"project:{project.name}",
                                  detail=str(file.relative_to(
                                      self.files.files_of(organization.slug, project,
                                                          str(body.get("repository"))))))
        return Reply({"saved": True, "path": file.name})

    # -- changing a playbook --------------------------------------------------

    def _unwritable(self, organization: Organization, person: Identity | None, project: Project,
                    repository: str, root: Path, file: Path, cut: bool = False) -> str:
        """Why this person cannot change a playbook here, or "": it needs the right to change
        the project, and a project whose files are a folder on the server (a Git repository's
        are a copy that its next sync replaces)."""
        if not (self.orgs.is_admin(person) or self.orgs.allows(
                organization, person, "config.edit", Thing("project", project.name))):
            return f"Changing {project.name}'s playbooks needs the right to change {project.name}."
        source = project.repositories[repository]
        if "path" not in source:
            where = source.get("git", "a Git repository")
            return (f"{project.name} reads its playbooks from {where}; "
                    f"Antsible keeps a copy of it, which a sync replaces. Change the playbook in "
                    f"the repository, then sync {project.name}.")
        if cut:
            return "This playbook is larger than Antsible edits."
        if not os.access(file, os.W_OK) or not os.access(file.parent, os.W_OK):
            return f"This server may not write {file}."
        return file_problem(root, file)

    def _playbook_file_found(self, person: Identity | None, body: dict[str, Any],
                             ) -> tuple[Organization, Project, Path, str] | Reply:
        """The organization, project, repository folder and playbook path a request names; only
        a playbook the project's scan found, so no request can name another file."""
        found = self._found(person, str(body.get("org", "")), "project.view",
                            str(body.get("project", "")))
        repository, path = body.get("repository"), body.get("path")
        if found is None or not found[1] or not isinstance(repository, str) \
                or not isinstance(path, str):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        organization, [project] = found
        if not any(book.repository == repository and book.path == path
                   for book in self.files.playbooks(organization.slug, project, unreadable=True)):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        return organization, project, self.files.files_of(organization.slug, project,
                                                          repository), path

    def _playbook_file(self, person: Identity | None, body: dict[str, Any],
                       ) -> tuple[Organization, Project, Path] | Reply:
        """The organization, project and file a change to a playbook names, when the person may
        change it there; or the reply saying why not. Only a playbook the project's scan found."""
        found = self._playbook_file_found(person, body)
        if isinstance(found, Reply):
            return found
        organization, project, root, path = found
        repository = str(body.get("repository"))
        file = root / path
        why  = self._unwritable(organization, person, project, repository, root, file)
        if why:
            return problem(why, HTTPStatus.CONFLICT)
        return organization, project, file

    def check_playbook(self, person: Identity | None, _signed_in_for: float | None,
                       body: dict[str, Any]) -> Reply:
        """Problems a playbook's new text would have: YAML that does not read, or that is not a
        list of plays."""
        text  = body.get("text")
        found = self._playbook_file(person, body)
        if isinstance(found, Reply):
            return found
        if not isinstance(text, str):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        return Reply({"problems": _playbook_problems(found[2], text), "summary": []})

    def save_playbook(self, person: Identity | None, _signed_in_for: float | None,
                      body: dict[str, Any]) -> Reply:
        """Write a playbook, where its project's files are a folder on the server, if it has not
        changed since it was read (``base``)."""
        text, base = body.get("text"), body.get("base")
        found = self._playbook_file(person, body)
        if isinstance(found, Reply):
            return found
        if not isinstance(text, str) or not isinstance(base, str):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        organization, project, file = found
        if len(text.encode("utf-8")) > MAX_SHOWN_BYTES:
            return problem("The playbook is too large.", HTTPStatus.CONFLICT)
        problems = _playbook_problems(file, text)
        if problems:
            return Reply({"error": "The playbook has problems; it was not saved.",
                          "problems": problems}, HTTPStatus.UNPROCESSABLE_ENTITY)
        now = file.read_text(encoding="utf-8", errors="replace")
        if hashlib.sha256(now.encode("utf-8")).hexdigest() != base:
            return problem("The playbook changed since it was opened; open it again.",
                           HTTPStatus.CONFLICT)
        try:
            replace_text(file, text)
        except OSError as error:
            return problem(f"The playbook could not be written: {error.strerror}.",
                           HTTPStatus.CONFLICT)
        self.orgs.activity.record(organization.slug, who(person), "project.file.edit",
                                  thing=f"project:{project.name}",
                                  detail=str(body.get("path")))
        return Reply({"saved": True})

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
