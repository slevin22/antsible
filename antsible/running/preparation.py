"""What every Ansible command for a launch needs before it starts: the template's credentials
and those its inventories' sources need, the library collections the project ticked, the project's
versioned files, its named inventories, and a private folder for all of it."""

# =============================================================================
# Imports
# =============================================================================

import secrets
import subprocess

from dataclasses import replace
from pathlib     import Path
from typing      import Any

from antsible.artifacts          import ArtifactStore
from antsible.config.model       import CREDENTIAL_KINDS, Credential, Organization
from antsible.inventories        import (Ask, InventoryFailed, InventoryPaths, ask_here,
                                         collections_for, credentials_for)
from antsible.library            import Library
from antsible.projects           import ProjectFiles
from antsible.running.commands   import PACKAGE_FOLDER
from antsible.processes          import run_bounded
from antsible.running.containers import Sandbox, podman, podman_environment, remove, wrap
from antsible.running.launches   import Launch
from antsible.running.private    import PRIVATE_FOLDER, private_base, sweep
from antsible.running.records    import LaunchRecords
from antsible.vault.store        import Vault


# =============================================================================
# Constants
# =============================================================================

# How long filtering an inventory for a run may take.
INVENTORY_FILTER_S = 120


# =============================================================================
# Helpers
# =============================================================================

def source_projects(organization: Organization, slug: str) -> set[str]:
    """The projects whose files an inventory reads: its sources', and those of the inventories
    it is made from."""
    found, seen, waiting = set(), set(), [slug]
    while waiting:
        name = waiting.pop()
        inventory = organization.inventories.get(name)
        if inventory is None or name in seen:
            continue
        seen.add(name)
        found |= {source.project for source in inventory.sources if source.kind == "project"}
        waiting += inventory.parts
    return found


def asker(sandbox: Sandbox | None, cwd: Path, seconds: float) -> Ask:
    """Runs an Ansible command in ``sandbox`` (a container of its own each time, seeing what the
    sandbox may), or as a process when there is none, as everything else then runs."""
    if sandbox is None:
        return ask_here

    def ask(command: list[str], env: dict[str, str]) -> subprocess.CompletedProcess[str]:
        box = replace(sandbox, name=f"{sandbox.name}-{secrets.token_hex(3)}")
        try:
            return run_bounded(wrap(command, env, cwd, box), cwd=cwd, env=podman_environment(env),
                               capture_output=True, text=True, timeout=seconds, check=False)
        finally:
            remove(box)
    return ask


# =============================================================================
# Core Logic
# =============================================================================

class Preparation:
    """Gathers what a launch's commands need. Shared by running and by listing."""

    def __init__(self, records: LaunchRecords, vault: Vault, files: ProjectFiles,
                 credentials_of: Any, library: Library | None = None, library_of: Any = None,
                 organization_of: Any = None, config_root: Path | None = None,
                 artifacts: ArtifactStore | None = None, image_of: Any = None) -> None:
        self.records   = records
        self.vault     = vault
        self.files     = files
        self.credentials_of = credentials_of
        self.library   = library
        self.artifacts = artifacts
        self._library_of     : Any = library_of or (lambda _organization: {})
        self.organization_of : Any = organization_of or (lambda _organization: None)
        # Reads inventories runs cannot use as saved (InventoryStore.ready_for_use), if set.
        self.ready_for_use   : Any = None
        self.inventory_paths = InventoryPaths(config_root, files) if config_root else None
        self.config_root     = config_root
        # The image an organization's project's commands run in (its environment; the
        # organization's default for no project), or None to run them as plain processes.
        self.image_of: Any   = image_of or (lambda _organization, _project: None)
        # Whether the server offers a secret integration (``onepassword``): instance.yml's
        # integrations, when whoever starts the server sets it.
        self.offers  : Any   = lambda _integration: True

    # -- private folders ------------------------------------------------------

    def private_base(self, organization: str) -> Path:
        """Where the organization's runs keep their private folders."""
        return private_base(organization, self.records.folder(organization) / PRIVATE_FOLDER)

    def sweep(self) -> None:
        """Remove private folders a stopped server left behind."""
        sweep([folder / PRIVATE_FOLDER for folder in self.records.every_folder()
               if (folder / PRIVATE_FOLDER).is_dir()])

    # -- what a launch needs --------------------------------------------------

    @staticmethod
    def built_in_fields() -> dict[str, str]:
        """The field each built-in credential kind hands over first."""
        return {kind: needed[0] for kind, (needed, _) in CREDENTIAL_KINDS.items()}

    def credentials(self, launch: Launch) -> list[Credential]:
        """The template's credentials, then those its inventories' dynamic sources need."""
        credentials  = self.credentials_of(launch.organization)
        found = self.organization_of(launch.organization)
        extra = credentials_for(found, launch.template.inventories) if found is not None else []
        names = [*launch.template.credentials, *(name for name in extra
                                          if name not in launch.template.credentials)]
        return [credentials[name] for name in names if name in credentials]

    def source_credentials(self, launch: Launch) -> set[str]:
        """The names of the credentials the template's inventories' sources need."""
        found = self.organization_of(launch.organization)
        if found is None:
            return set()
        return set(credentials_for(found, launch.template.inventories))

    def _collection_names(self, launch: Launch) -> list[str]:
        """The library collections a launch uses: its project's ticked ones, then those its
        inventories' plugins need."""
        found = self.organization_of(launch.organization)
        extra = collections_for(found, launch.template.inventories) if found is not None else []
        return [*launch.project.collections,
                *(name for name in extra if name not in launch.project.collections)]

    def collections(self, launch: Launch, private: Path) -> Path | None:
        """A collections folder holding only the library collections the launch uses."""
        names = self._collection_names(launch)
        return self._collections_folder(launch.organization, names, private)

    def inventory_collections(self, organization: str, slug: str, private: Path) -> Path | None:
        """A collections folder holding the library collections an inventory's plugins need."""
        found = self.organization_of(organization)
        names = collections_for(found, [slug]) if found is not None else []
        return self._collections_folder(organization, names, private)

    def _collections_folder(self, organization: str, names: list[str],
                            private: Path) -> Path | None:
        if self.library is None or not names:
            return None
        versions = self._library_of(organization)
        wanted = {name: versions[name] for name in names if name in versions}
        return self.library.collections_path(organization, wanted, private / "library")

    def artifact_library(self, launch: Launch) -> Path | None:
        """The project's versioned files, which its runs may read."""
        if self.artifacts is None:
            return None
        return self.artifacts.library_folder(launch.organization, launch.project.slug)

    def inventories(self, launch: Launch, private: Path, env: dict[str, str],
                    ask: Ask | None = None, reading: bool = True) -> list[str] | None:
        """The paths of the template's named inventories, or None when it names a path. Ansible
        filters inventories through ``ask``; left out, in the launch's own container. Without
        ``reading`` (a selection check, a survey question's options), no source is read: only
        what was read before is used, and an inventory never read is refused."""
        if not launch.template.inventories:
            return None
        found = self.organization_of(launch.organization)
        if found is None or self.inventory_paths is None:
            raise InventoryFailed("Named inventories cannot be read on this server.")
        # Runs use the hosts as last read: read first only what was never read, or what is
        # older than its inventory's cache timeout.
        if reading and self.ready_for_use is not None:
            self.ready_for_use(found, launch.template.inventories,
                               f"a run of {launch.template.name}")
        if ask is None:
            ask = asker(self.sandbox(launch, private), private, INVENTORY_FILTER_S)
        paths = self.inventory_paths.paths(found, launch.template.inventories, private, env,
                                           use_saved=True, saved_only=not reading, ask=ask)
        if not paths:
            raise InventoryFailed("Its inventories have not been read yet: read them on the "
                                  "Inventory page, or run it, which reads them first.")
        return paths

    # -- containers -----------------------------------------------------------

    def sandbox(self, launch: Launch, private: Path, run_folder: Path | None = None,
                ) -> Sandbox | None:
        """Where a launch's command runs: a container of its environment's image that sees only
        its private folder, its run folder, its project's files and Antsible's plugins; or
        None when commands run as processes (no Podman, or no image)."""
        image = self.image_of(launch.organization, launch.project)
        if image is None or podman() is None:
            return None
        organization = launch.organization
        reads = [PACKAGE_FOLDER, *self.files.roots(organization, launch.project).values()]
        if self.library is not None and self._collection_names(launch):
            reads.append(self.library.folder_of(organization))
        library = self.artifact_library(launch)
        if library is not None:
            reads.append(library)
        if launch.template.inventories and self.config_root is not None:
            reads.append(self.config_root / "orgs" / organization / "inventories")
            # The projects its inventories' sources are in: their group_vars/ and host_vars/
            # are read beside the saved listings that stand for them.
            found = self.organization_of(organization)
            if found is not None:
                for name in sorted({project for slug in launch.template.inventories
                                    for project in source_projects(found, slug)}):
                    if name in found.projects and name != launch.project.slug:
                        reads += list(self.files.roots(organization,
                                                       found.projects[name]).values())
        writes = [private, *([run_folder] if run_folder is not None else [])]
        return Sandbox(image, reads=tuple(reads), writes=tuple(writes))

    def inventory_sandbox(self, organization: str, private: Path,
                          slug: str = "") -> Sandbox | None:
        """Where reading a named inventory runs: the organization's default environment, seeing
        only the private folder, its inventories and the files of the projects its sources are
        in (through the inventories it filters or combines), never every project's."""
        image = self.image_of(organization, None)
        if image is None or podman() is None:
            return None
        reads = [PACKAGE_FOLDER]
        if self.config_root is not None:
            reads.append(self.config_root / "orgs" / organization / "inventories")
        found = self.organization_of(organization)
        if found is not None:
            for name in sorted(source_projects(found, slug)):
                if name in found.projects:
                    reads += list(self.files.roots(organization, found.projects[name]).values())
            if self.library is not None and collections_for(found, [slug]):
                # The collections folder links into the library's installed copies.
                reads.append(self.library.folder_of(organization))
        return Sandbox(image, reads=tuple(reads), writes=(private,))
