"""Web routes for inventories: each one with its hosts and groups as last read, reading one
again, and every host across the organization's inventories, one row per host name.

Viewing needs ``view`` on the inventory and reading it again needs ``run``, since that asks
its dynamic sources. Variables that look like secrets are never shown.
"""

# =============================================================================
# Imports
# =============================================================================

from http    import HTTPStatus
from pathlib import Path
from typing  import Any


from ansible_log_viewer.access          import WHOLE_ORGANIZATION, Thing
from ansible_log_viewer.activity        import who
from ansible_log_viewer.auth.identity   import Identity
from ansible_log_viewer.auth_routes     import Reply, problem
from ansible_log_viewer.config.model    import Inventory, Organization
from ansible_log_viewer.config.yaml_lines import YamlProblem, read_yaml
from ansible_log_viewer.config_edits    import link_in
from ansible_log_viewer.inventory_store import InventoryStore
from ansible_log_viewer.org_routes      import NOT_FOUND, OrgRoutes


# =============================================================================
# Constants
# =============================================================================

HOSTS_FOLDER   = "hosts"
HOSTS_FILE     = "hosts.yml"
MAX_FILE_BYTES = 1024 * 1024


# =============================================================================
# Core Logic
# =============================================================================

class InventoryRoutes:
    """Answers inventory requests; the server only passes them on."""

    def __init__(self, orgs: OrgRoutes, store: InventoryStore) -> None:
        self.orgs  = orgs
        self.store = store

    def _organization(self, person: Identity | None, slug: str) -> Organization | None:
        found = self.orgs.watcher.config.organizations.get(slug)
        mine  = self.orgs.organizations_for(person)
        if found is None or not any(org.slug == slug for org in mine):
            return None
        return found

    def _visible(self, organization: Organization, person: Identity | None,
                 action: str = "inventory.view") -> list[Inventory]:
        return [inventory for inventory in sorted(organization.inventories.values(),
                                                  key=lambda item: item.name.lower())
                if self.orgs.allows(organization, person, action,
                                    Thing("inventory", inventory.name))]

    def _view(self, organization: Organization, person: Identity | None,
              inventory: Inventory) -> dict[str, Any]:
        saved = self.store.saved(organization.slug, inventory.slug)
        thing = Thing("inventory", inventory.name)
        users = [{"project": project.slug, "slug": template.slug, "name": template.name}
                 for project in organization.projects.values()
                 for template in project.templates.values()
                 if inventory.slug in template.inventories]
        return {
            "slug": inventory.slug, "name": inventory.name, "description": inventory.description,
            "kind": inventory.kind, "file": inventory.file, "folder": inventory.folder,
            "source": inventory.source, "from": inventory.base, "limit": inventory.limit,
            "combine": list(inventory.combine), "keys": list(inventory.keys),
            "state": saved.get("state"), "at": saved.get("at", ""),
            "message": saved.get("message", ""), "host_count": len(saved.get("hosts", [])),
            "templates": users,
            "can_sync": self.orgs.allows(organization, person, "inventory.sync", thing),
            "can_edit": self.orgs.is_admin(person) or self.orgs.allows(
                organization, person, "config.edit", thing),
        }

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
        saved = self.store.saved(organization.slug, found.slug)
        return Reply({**self._view(organization, person, found),
                      "hosts": saved.get("hosts", []), "groups": saved.get("groups", {})})

    def files(self, person: Identity | None, slug: str, inventory_slug: str) -> Reply:
        """An inventory's own Ansible files, read as data for the hosts editor: hosts.yml, each
        group's and host's variables, and the other files (dynamic sources) by name. Only for
        those who may change them, since variables there are shown as written."""
        organization = self._organization(person, slug)
        found = organization.inventories.get(inventory_slug) if organization else None
        if organization is None or found is None or found.kind != "files" \
                or not self._view(organization, person, found)["can_edit"]:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        hosts = self.orgs.watcher.root / found.folder / HOSTS_FOLDER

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
        return Reply({"folder": f"{found.folder}/{HOSTS_FOLDER}", "header": header,
                      "hosts_file": f"{found.folder}/{HOSTS_FOLDER}/{HOSTS_FILE}",
                      "hosts": read(main) if main.is_file() else None,
                      "readable": not main.is_file() or read(main) is not None,
                      "group_vars": variables("group_vars"), "host_vars": variables("host_vars"),
                      "sources": others})

    def hosts(self, person: Identity | None, slug: str) -> Reply:
        """Every host in the inventories a person may see, once per name, with each inventory
        it is in and its groups and variables there."""
        organization = self._organization(person, slug)
        if organization is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        found: dict[str, dict[str, Any]] = {}
        for inventory in self._visible(organization, person):
            saved = self.store.saved(organization.slug, inventory.slug)
            for host in saved.get("hosts", []):
                entry = found.setdefault(host["name"], {"name": host["name"], "in": []})
                entry["in"].append({"slug": inventory.slug, "name": inventory.name,
                                    "kind": inventory.kind, "groups": host["groups"],
                                    "vars": host["vars"]})
        return Reply({"hosts": sorted(found.values(), key=lambda item: item["name"]),
                      "inventories": [{"slug": item.slug, "name": item.name,
                                       "at": self.store.saved(organization.slug,
                                                              item.slug).get("at", "")}
                                      for item in self._visible(organization, person)]})

    def sync(self, person: Identity | None, _signed_in_for: float | None,
             body: dict[str, Any]) -> Reply:
        """Read an inventory again, in the background."""
        slug, inventory_slug = body.get("org"), body.get("inventory")
        if not isinstance(slug, str) or not isinstance(inventory_slug, str):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        organization = self._organization(person, slug)
        found = next((item for item in self._visible(organization, person, "inventory.sync")
                      if item.slug == inventory_slug), None) if organization else None
        if organization is None or found is None:
            if organization is not None:
                self.orgs.activity.record(slug, who(person), "refused",
                                          thing=f"inventory:{inventory_slug}")
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        started = self.store.sync(organization, found.slug)
        if started:
            self.orgs.activity.record(organization.slug, who(person), "inventory.sync",
                                      thing=f"inventory:{found.name}")
        return Reply({"started": started}, HTTPStatus.ACCEPTED if started else HTTPStatus.OK)
