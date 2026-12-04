"""Web routes for inventories: each one with its hosts and groups as last read, reading one
again, every host across the organization's inventories, one row per host name, and the file a
source reads, to change it.

Viewing needs ``view`` on the inventory and reading it again needs ``run``, since that asks
its dynamic sources. Variables that look like secrets are never shown. A source's file is shown
only to those who may change it: the inventory's own files through the config editor, a
project's file to those who may change the project, and written only where the project's files
are a folder on the server (a Git repository's are a copy, changed in the repository).
"""

# =============================================================================
# Imports
# =============================================================================

import hashlib
import os

from dataclasses import asdict
from http    import HTTPStatus
from pathlib import Path
from typing  import Any



from antsible.access            import WHOLE_ORGANIZATION, Thing
from antsible.activity          import who
from antsible.auth.identity     import Identity
from antsible.routes.auth       import Reply, problem
from antsible.config.model      import Inventory, InventorySource, Organization, Project
from antsible.config.yaml_lines import YamlProblem, read_yaml
from antsible.config.edits      import link_in
from antsible.inventory_store   import InventoryStore
from antsible.routes.orgs       import NOT_FOUND, OrgRoutes
from antsible.repo_files        import file_problem, replace_text, text_problems


# =============================================================================
# Constants
# =============================================================================

HOSTS_FOLDER   = "hosts"
HOSTS_FILE     = "hosts.yml"
MAX_FILE_BYTES = 1024 * 1024
# Where the Groups editor puts an inventory's own groups and its rules when it has none yet.
GROUPS_FILE    = "groups"
RULES_FILE     = "rules"


# =============================================================================
# Helpers
# =============================================================================

# =============================================================================
# Core Logic
# =============================================================================

class InventoryRoutes:
    """Answers inventory requests; the server only passes them on."""

    def __init__(self, orgs: OrgRoutes, store: InventoryStore, files: Any = None) -> None:
        self.orgs  = orgs
        self.store = store
        # Where projects' files are (ProjectFiles), for sources that read one.
        self.project_files = files

    def _organization(self, person: Identity | None, slug: str) -> Organization | None:
        return self.orgs.member_of(person, slug)

    def _visible(self, organization: Organization, person: Identity | None,
                 action: str = "inventory.view") -> list[Inventory]:
        return [inventory for inventory in sorted(organization.inventories.values(),
                                                  key=lambda item: item.name.lower())
                if self.orgs.allows(organization, person, action,
                                    Thing("inventory", inventory.name))]

    def _view(self, organization: Organization, person: Identity | None,
              inventory: Inventory) -> dict[str, Any]:
        saved = self.store.saved(organization.slug, inventory)
        thing = Thing("inventory", inventory.name)
        users = [{"project": project.slug, "slug": template.slug, "name": template.name}
                 for project in organization.projects.values()
                 for template in project.templates.values()
                 if inventory.slug in template.inventories]
        return {
            "slug": inventory.slug, "name": inventory.name, "description": inventory.description,
            "kind": inventory.kind, "file": inventory.file, "folder": inventory.folder,
            "sources": [{**asdict(source), **next((entry for entry in saved["sources"]
                                                   if entry["name"] == source.name), {})}
                        for source in inventory.sources],
            "credentials": list(inventory.credentials),
            "collections": list(inventory.collections),
            "cache_minutes": inventory.cache_minutes,
            "state": saved.get("state"), "at": saved.get("at", ""),
            "message": saved.get("message", ""), "host_count": len(saved.get("hosts", [])),
            "templates": users,
            "can_sync": self.orgs.allows(organization, person, "inventory.sync", thing),
            "can_edit": self._can_edit(organization, person, inventory),
        }

    def _can_edit(self, organization: Organization, person: Identity | None,
                  inventory: Inventory) -> bool:
        return self.orgs.is_admin(person) or self.orgs.allows(
            organization, person, "config.edit", Thing("inventory", inventory.name))

    def inventories_of(self, person: Identity | None, slug: str) -> Reply:
        """The inventories a person may see, with how each was last read."""
        organization = self._organization(person, slug)
        if organization is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        return Reply({"inventories": [self._view(organization, person, inventory)
                                      for inventory in self._visible(organization, person)],
                      "folder": f"orgs/{organization.slug}/inventories",
                      "can_create": self.orgs.is_admin(person) or self.orgs.allows(
                          organization, person, "config.edit", WHOLE_ORGANIZATION)})

    def inventory(self, person: Identity | None, slug: str, inventory_slug: str) -> Reply:
        """One inventory, with its hosts and groups as last read."""
        organization = self._organization(person, slug)
        found = next((item for item in self._visible(organization, person)
                      if item.slug == inventory_slug), None) if organization else None
        if organization is None or found is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        saved = self.store.saved(organization.slug, found)
        return Reply({**self._view(organization, person, found),
                      "hosts": saved.get("hosts", []), "groups": saved.get("groups", {})})

    def files(self, person: Identity | None, slug: str, inventory_slug: str,
              source: str = "") -> Reply:
        """An inventory's own Ansible files, read as data for the hosts editor: hosts.yml, each
        group's and host's variables, and the other files (dynamic sources) by name, in its
        hosts/ folder or the folder another source of its own names. Only for those who may
        change them, since variables there are shown as written."""
        organization = self._organization(person, slug)
        found = organization.inventories.get(inventory_slug) if organization else None
        chosen = (found.source(source) if source else found.source_files(HOSTS_FOLDER)) \
            if found else None
        if organization is None or found is None or chosen is None or chosen.kind != "files" \
                or not self._view(organization, person, found)["can_edit"]:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        place = chosen.files.rstrip("/")
        hosts = self.orgs.watcher.root / found.folder / place
        if hosts.exists() and not hosts.is_dir():
            return problem(f"{chosen.name} is a file, not a folder of hosts.", HTTPStatus.NOT_FOUND)

        # Files are read with the config reader's limits (no anchors or aliases, which could
        # grow without bound once sent as JSON), and never through a link.
        def read(path: Path) -> Any:
            if link_in(self.orgs.watcher.root, path):
                return None
            try:
                return read_yaml(path.read_text(encoding="utf-8")).value
            except (OSError, YamlProblem, UnicodeDecodeError):
                return None

        def variables(folder: str) -> dict[str, Any]:
            place = hosts / folder
            return {path.name.rsplit(".", 1)[0]: read(path) or {}
                    for path in sorted(place.glob("*.y*ml")) if path.is_file()} \
                if place.is_dir() else {}

        main = hosts / HOSTS_FILE
        others = sorted(str(path.relative_to(self.orgs.watcher.root))
                        for path in hosts.glob("*") if path.is_file() and path != main) \
            if hosts.is_dir() else []
        header = []
        if main.is_file() and not main.is_symlink():
            for line in main.read_text(encoding="utf-8", errors="replace").splitlines():
                if not line.startswith("#"):
                    break
                header.append(line)
        return Reply({"folder": f"{found.folder}/{place}", "header": header,
                      "hosts_file": f"{found.folder}/{place}/{HOSTS_FILE}",
                      "hosts": read(main) if main.is_file() else None,
                      "readable": not main.is_file() or read(main) is not None,
                      "group_vars": variables("group_vars"), "host_vars": variables("host_vars"),
                      "sources": others})

    # -- the Groups editor -----------------------------------------------------

    def _own_yaml(self, path: Path) -> Any:
        """A file of an inventory's own as data, read with the config reader's limits and never
        through a link; None when it cannot be read so."""
        if link_in(self.orgs.watcher.root, path) or not path.is_file():
            return None
        try:
            return read_yaml(path.read_text(encoding="utf-8")).value
        except (OSError, YamlProblem, UnicodeDecodeError):
            return None

    def _free_name(self, folder: Path, stem: str) -> str:
        """A file name in ``folder`` nothing has yet: groups.yml, else groups-2.yml and on."""
        name, count = f"{stem}.yml", 2
        while (folder / name).exists() or (folder / name).is_symlink():
            name, count = f"{stem}-{count}.yml", count + 1
        return name

    def groups(self, person: Identity | None, slug: str, inventory_slug: str) -> Reply:
        """What the Groups editor starts from: the inventory's own groups file (hosts added by
        hand and groups of chosen hosts: a YAML inventory file a ``files`` source names, not a
        plugin's config) as data, and its rules file as text, each with the source that reads
        it; or, when there is none, the file name a new one would have. Only for those who may
        change the inventory."""
        organization = self._organization(person, slug)
        found = organization.inventories.get(inventory_slug) if organization else None
        if organization is None or found is None \
                or not self._view(organization, person, found)["can_edit"]:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        folder = self.orgs.watcher.root / found.folder
        static: dict[str, Any] = {"source": "", "path": "", "hosts": None, "readable": True}
        for source in reversed(found.sources):
            if source.kind != "files" or "/" in source.files.rstrip("/") \
                    or not source.files.endswith((".yml", ".yaml")):
                continue
            data = self._own_yaml(folder / source.files)
            if isinstance(data, dict) and "plugin" in data:
                continue  # A dynamic source's settings, edited as text.
            static = {"source": source.name, "path": f"{found.folder}/{source.files}",
                      "hosts": data, "readable": data is not None
                      or not (folder / source.files).exists()}
            break
        if not static["source"]:
            static["path"] = f"{found.folder}/{self._free_name(folder, GROUPS_FILE)}"
        rules = next((source for source in found.sources if source.kind == "rules"), None)
        place = folder / rules.rules if rules is not None else None
        text = ""
        if place is not None and place.is_file() and not link_in(self.orgs.watcher.root, place):
            text = place.read_bytes()[:MAX_FILE_BYTES].decode("utf-8", "replace")
        return Reply({
            "folder": found.folder, "file": found.file, "static": static,
            "rules": {"source": rules.name if rules is not None else "",
                      "path": f"{found.folder}/{rules.rules}" if rules is not None
                              else f"{found.folder}/{self._free_name(folder, RULES_FILE)}",
                      "text": text}})

    # -- a source's file -------------------------------------------------------

    def _project_file(self, organization: Organization, person: Identity | None,
                      inventory_slug: str, name: str,
                      ) -> tuple[Project, InventorySource, Path, Path] | Reply:
        """The project, source, repository root and file a project source reads, if the person
        may change that project; or the reply saying why not."""
        inventory = organization.inventories.get(inventory_slug)
        source    = inventory.source(name) if inventory else None
        if inventory is None or source is None or not any(
                item.slug == inventory.slug for item in self._visible(organization, person)):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        if source.kind != "project":
            return problem(f"{source.name} is not a project's file.", HTTPStatus.NOT_FOUND)
        project = organization.projects.get(source.project)
        if project is None or self.project_files is None:
            return problem(f"There is no project “{source.project}”.", HTTPStatus.NOT_FOUND)
        if not (self.orgs.is_admin(person) or self.orgs.allows(
                organization, person, "config.edit", Thing("project", project.name))):
            return problem(f"Changing {project.name}'s files needs the right to change "
                           f"{project.name}.", HTTPStatus.FORBIDDEN)
        repository = source.repository or next(iter(project.repositories))
        root = self.project_files.files_of(organization.slug, project, repository)
        return project, source, root, root / source.path

    def _not_inventory(self, organization: Organization, project: Project, repository: str,
                       source: InventorySource) -> str:
        """Why a project's file may not be changed here, or nothing: only files the project's
        scan takes for inventories, never a playbook, role or script that happens to be named."""
        listed = self.project_files.inventory_files(organization.slug, project) \
            if self.project_files is not None else []
        if {"repository": repository, "path": source.path} in listed:
            return ""
        return (f"{source.path} does not look like an inventory file, so it is not changed "
                f"here; change it in {project.name}'s folder.")

    def source_file(self, person: Identity | None, slug: str, inventory_slug: str,
                    name: str) -> Reply:
        """Where the file a source reads can be changed. A source of the inventory's own is
        changed in the config editor (a file) or the hosts editor (a folder); a project's file
        is sent here with whether it can be written, and why not."""
        organization = self._organization(person, slug)
        inventory = organization.inventories.get(inventory_slug) if organization else None
        source = inventory.source(name) if inventory else None
        if organization is None or inventory is None or source is None or not any(
                item.slug == inventory.slug for item in self._visible(organization, person)):
            # An inventory a person may not see answers as one that does not exist.
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        if source.kind == "inventory":
            return Reply({"where": "inventory", "inventory": source.inventory})
        if source.kind == "rules":
            if not self._can_edit(organization, person, inventory):
                return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
            return Reply({"where": "config", "path": f"{inventory.folder}/{source.rules}"})
        if source.kind == "files":
            if not self._can_edit(organization, person, inventory):
                return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
            path = self.orgs.watcher.root / inventory.folder / source.files
            relative = f"{inventory.folder}/{source.files.rstrip('/')}"
            # An existing file is a file (Ansible's most common name for one is "hosts"); only
            # a folder, or a name that is not there yet and has no suffix, is a folder of hosts.
            if path.is_dir() or (not path.exists() and not path.suffix):
                return Reply({"where": "folder", "folder": relative})
            return Reply({"where": "config", "path": relative})
        found = self._project_file(organization, person, inventory_slug, name)
        if isinstance(found, Reply):
            return found
        project, source, root, path = found
        repository = source.repository or next(iter(project.repositories))
        shown = f"{source.path} in {project.name}"
        if "path" not in project.repositories[repository]:
            address = project.repositories[repository].get("git", "its Git repository")
            return Reply({"where": "project", "shown": shown, "writable": False, "text": "",
                          "why": f"{project.name} reads {source.path} from {address}; Antsible "
                                 f"keeps a copy of it, which a sync replaces. Change the file in "
                                 f"the repository, then sync {project.name}."})
        problem_text = file_problem(root, path) or self._not_inventory(organization, project,
                                                                        repository, source)
        if problem_text:
            return Reply({"where": "project", "shown": shown, "writable": False, "text": "",
                          "why": problem_text})
        data = path.read_bytes()[:MAX_FILE_BYTES + 1]
        if len(data) > MAX_FILE_BYTES:
            return Reply({"where": "project", "shown": shown, "writable": False, "text": "",
                          "why": f"{source.path} is larger than Antsible edits."})
        text = data.decode("utf-8", "replace")
        writable = os.access(path, os.W_OK) and os.access(path.parent, os.W_OK)
        return Reply({"where": "project", "shown": shown, "path": source.path, "text": text,
                      "base": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                      "writable": writable,
                      "why": "" if writable else f"This server may not write {path}."})

    def check_source_file(self, person: Identity | None, _signed_in_for: float | None,
                          body: dict[str, Any]) -> Reply:
        """Problems a project source's new text would have: YAML that does not read. (INI and
        other formats are Ansible's to judge.)"""
        text = body.get("text")
        organization = self._organization(person, str(body.get("org", "")))
        if organization is None or not isinstance(text, str):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        found = self._project_file(organization, person, str(body.get("inventory", "")),
                                   str(body.get("source", "")))
        if isinstance(found, Reply):
            return found
        return Reply({"problems": text_problems(found[3], text), "summary": []})

    def save_source_file(self, person: Identity | None, _signed_in_for: float | None,
                         body: dict[str, Any]) -> Reply:
        """Write a project source's file, where the project's files are a folder on the
        server, if it has not changed since it was read (``base``)."""
        text, base = body.get("text"), body.get("base")
        organization = self._organization(person, str(body.get("org", "")))
        if organization is None or not isinstance(text, str) or not isinstance(base, str):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        found = self._project_file(organization, person, str(body.get("inventory", "")),
                                   str(body.get("source", "")))
        if isinstance(found, Reply):
            return found
        project, source, root, path = found
        repository = source.repository or next(iter(project.repositories))
        if "path" not in project.repositories[repository]:
            return problem(f"{project.name}'s files come from a Git repository; change "
                           f"{source.path} there.", HTTPStatus.CONFLICT)
        refused = file_problem(root, path) or self._not_inventory(
            organization, project, repository, source) or (
            "The file is too large." if len(text.encode("utf-8")) > MAX_FILE_BYTES else "")
        if refused:
            return problem(refused, HTTPStatus.CONFLICT)
        problems = text_problems(path, text)
        if problems:
            return Reply({"error": "The file has problems; it was not saved.",
                          "problems": problems}, HTTPStatus.UNPROCESSABLE_ENTITY)
        now = path.read_text(encoding="utf-8", errors="replace")
        if hashlib.sha256(now.encode("utf-8")).hexdigest() != base:
            return problem("The file changed since it was opened; open it again.",
                           HTTPStatus.CONFLICT)
        try:
            replace_text(path, text)
        except OSError as error:
            return problem(f"The file could not be written: {error.strerror}.",
                           HTTPStatus.CONFLICT)
        self.orgs.activity.record(organization.slug, who(person), "project.file.edit",
                                  thing=f"project:{project.name}", detail=source.path)
        return Reply({"saved": True})

    def hosts(self, person: Identity | None, slug: str) -> Reply:
        """Every host in the inventories a person may see, once per name, with each inventory
        it is in and its groups and variables there."""
        organization = self._organization(person, slug)
        if organization is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        found: dict[str, dict[str, Any]] = {}
        for inventory in self._visible(organization, person):
            saved = self.store.saved(organization.slug, inventory)
            for host in saved.get("hosts", []):
                entry = found.setdefault(host["name"], {"name": host["name"], "in": []})
                entry["in"].append({"slug": inventory.slug, "name": inventory.name,
                                    "kind": inventory.kind, "groups": host["groups"],
                                    "vars": host["vars"], "sources": host.get("sources", [])})
        return Reply({"hosts": sorted(found.values(), key=lambda item: item["name"]),
                      "inventories": [{"slug": item.slug, "name": item.name,
                                       "at": self.store.saved(organization.slug,
                                                              item).get("at", "")}
                                      for item in self._visible(organization, person)]})

    def sync(self, person: Identity | None, _signed_in_for: float | None,
             body: dict[str, Any]) -> Reply:
        """Read an inventory again, in the background: all its sources, or the one named."""
        slug, inventory_slug = body.get("org"), body.get("inventory")
        source = body.get("source") or ""
        if not isinstance(slug, str) or not isinstance(inventory_slug, str) \
                or not isinstance(source, str):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        organization = self._organization(person, slug)
        found = next((item for item in self._visible(organization, person, "inventory.sync")
                      if item.slug == inventory_slug), None) if organization else None
        if organization is None or found is None:
            if organization is not None:
                self.orgs.activity.record(slug, who(person), "refused",
                                          thing=f"inventory:{inventory_slug}")
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        if source and found.source(source) is None:
            return problem(f"{found.name} has no source “{source}”.", HTTPStatus.NOT_FOUND)
        started = self.store.sync(organization, found.slug, source, who(person))
        if started:
            self.orgs.activity.record(organization.slug, who(person), "inventory.sync",
                                      thing=f"inventory:{found.name}",
                                      **({"detail": f"source {source}"} if source else {}))
        return Reply({"started": started}, HTTPStatus.ACCEPTED if started else HTTPStatus.OK)
