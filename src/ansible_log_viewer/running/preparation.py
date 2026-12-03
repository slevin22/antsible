"""What every Ansible command for a launch needs before it starts: the template's keys and those
its inventories' sources need, the library collections the project ticked, the project's
versioned files, its named inventories, and a private folder for all of it."""

# =============================================================================
# Imports
# =============================================================================

from pathlib import Path
from typing  import Any

from ansible_log_viewer.artifacts         import ArtifactStore
from ansible_log_viewer.config.model      import KEY_KINDS, Key
from ansible_log_viewer.inventories       import InventoryFailed, InventoryPaths, keys_for
from ansible_log_viewer.library           import Library
from ansible_log_viewer.projects          import ProjectFiles
from ansible_log_viewer.running.launches  import Launch
from ansible_log_viewer.running.private   import PRIVATE_FOLDER, private_base, sweep
from ansible_log_viewer.running.records   import LaunchRecords
from ansible_log_viewer.vault.store       import Vault


# =============================================================================
# Core Logic
# =============================================================================

class Preparation:
    """Gathers what a launch's commands need. Shared by running and by listing."""

    def __init__(self, records: LaunchRecords, vault: Vault, files: ProjectFiles, keys_of: Any,
                 library: Library | None = None, library_of: Any = None,
                 organization_of: Any = None, config_root: Path | None = None,
                 artifacts: ArtifactStore | None = None) -> None:
        self.records   = records
        self.vault     = vault
        self.files     = files
        self.keys_of   = keys_of
        self.library   = library
        self.artifacts = artifacts
        self._library_of     : Any = library_of or (lambda _organization: {})
        self.organization_of : Any = organization_of or (lambda _organization: None)
        self.inventory_paths = InventoryPaths(config_root, files) if config_root else None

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
        """The field each built-in key kind hands over first."""
        return {kind: needed[0] for kind, (needed, _) in KEY_KINDS.items()}

    def keys(self, launch: Launch) -> list[Key]:
        """The template's keys, then those its inventories' dynamic sources need."""
        keys  = self.keys_of(launch.organization)
        found = self.organization_of(launch.organization)
        extra = keys_for(found, launch.template.inventories) if found is not None else []
        names = [*launch.template.keys, *(name for name in extra
                                          if name not in launch.template.keys)]
        return [keys[name] for name in names if name in keys]

    def source_keys(self, launch: Launch) -> set[str]:
        """The names of the keys the template's inventories' sources need."""
        found = self.organization_of(launch.organization)
        return set(keys_for(found, launch.template.inventories)) if found is not None else set()

    def collections(self, launch: Launch, private: Path) -> Path | None:
        """A collections folder holding only the library collections the project ticked."""
        if self.library is None or not launch.project.collections:
            return None
        versions = self._library_of(launch.organization)
        wanted = {name: versions[name] for name in launch.project.collections if name in versions}
        return self.library.collections_path(launch.organization, wanted, private / "library")

    def artifact_library(self, launch: Launch) -> Path | None:
        """The project's versioned files, which its runs may read."""
        if self.artifacts is None:
            return None
        return self.artifacts.library_folder(launch.organization, launch.project.slug)

    def inventories(self, launch: Launch, private: Path, env: dict[str, str]) -> list[str] | None:
        """The paths of the template's named inventories, or None when it names a path."""
        if not launch.template.inventories:
            return None
        found = self.organization_of(launch.organization)
        if found is None or self.inventory_paths is None:
            raise InventoryFailed("Named inventories cannot be read on this server.")
        return self.inventory_paths.paths(found, launch.template.inventories, private, env)
