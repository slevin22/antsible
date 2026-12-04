"""Inventories as a run sees them: the --inventory paths that stand for named inventories, and
the credentials their dynamic sources need.

An inventory is its sources in order, each one or more --inventory paths, which Ansible merges.
A ``files`` source is a folder or file of the inventory's own (``hosts/`` by default), which
Ansible reads natively: static hosts, ``group_vars/`` and ``host_vars/``, and dynamic source
configs such as ``aws_ec2.yml``. A ``project`` source is a file in a project's repository. An
``inventory`` source is another inventory's paths; with a ``limit`` it is written for each run
from ``ansible-inventory --list --export --limit``, so it holds just the matching hosts, with
their groups and variables.
"""

# =============================================================================
# Imports
# =============================================================================

import shutil
import subprocess

from collections.abc import Callable
from pathlib         import Path

from antsible.config.model import Inventory, InventorySource, Organization
from antsible.handoff      import HandoffFailed
from antsible.projects     import ProjectFiles
from antsible.processes    import run_bounded


# =============================================================================
# Constants
# =============================================================================

HOSTS_FOLDER     = "hosts"
FILTER_TIMEOUT_S = 120
DEPTH_LIMIT      = 10


# =============================================================================
# Types
# =============================================================================

class InventoryFailed(HandoffFailed):
    """An inventory could not be given to a run. The message is safe to show."""


# =============================================================================
# Core Logic
# =============================================================================

def _gathered(organization: Organization, names: tuple[str, ...] | list[str],
              part: Callable[[Inventory], tuple[str, ...]]) -> list[str]:
    """One kind of thing the named inventories list, through what they are made from, in order."""
    found: list[str] = []
    waiting, seen = list(names), set()
    while waiting:
        name = waiting.pop(0)
        inventory = organization.inventories.get(name)
        if inventory is None or name in seen:
            continue
        seen.add(name)
        found += [item for item in part(inventory) if item not in found]
        waiting += inventory.parts
    return found


def credentials_for(organization: Organization, names: tuple[str, ...] | list[str]) -> list[str]:
    """Every credential the named inventories need, through what they are made from, in order."""
    return _gathered(organization, names, lambda inventory: inventory.credentials)


def collections_for(organization: Organization, names: tuple[str, ...] | list[str]) -> list[str]:
    """Every library collection the named inventories need, through what they are made from."""
    return _gathered(organization, names, lambda inventory: inventory.collections)


class InventoryPaths:
    """Works out the --inventory paths for named inventories."""

    def __init__(self, config_root: Path, files: ProjectFiles) -> None:
        self.config_root = config_root
        self.files       = files

    def paths(self, organization: Organization, names: tuple[str, ...] | list[str],
              private: Path, env: dict[str, str], depth: int = 0) -> list[str]:
        """The paths, in order. Filtered inventories are written into ``private``, using
        ``env`` (which carries the credentials) to read what they filter."""
        if depth > DEPTH_LIMIT:
            raise InventoryFailed("Inventories are made from each other too deeply.")
        paths: list[str] = []
        for name in names:
            inventory = organization.inventories.get(name)
            if inventory is None:
                raise InventoryFailed(f"There is no inventory “{name}”.")
            paths += self._paths_of(organization, inventory, private, env, depth)
        return paths

    def _paths_of(self, organization: Organization, inventory: Inventory, private: Path,
                  env: dict[str, str], depth: int) -> list[str]:
        return [path for index, source in enumerate(inventory.sources)
                for path in self._source_paths(organization, inventory, index, source, private,
                                               env, depth)]

    def source_paths(self, organization: Organization, inventory: Inventory, name: str,
                     private: Path, env: dict[str, str]) -> list[str]:
        """The paths of one source of an inventory, to read it by itself."""
        for index, source in enumerate(inventory.sources):
            if source.name == name:
                return self._source_paths(organization, inventory, index, source, private,
                                          env, 0)
        raise InventoryFailed(f"The inventory {inventory.name} has no source “{name}”.")

    def _source_paths(self, organization: Organization, inventory: Inventory, index: int,
                      source: InventorySource, private: Path, env: dict[str, str],
                      depth: int) -> list[str]:
        if source.kind == "inventory" and source.limit:
            return [self._filtered(organization, inventory, index, source, private, env, depth)]
        if source.kind == "inventory":
            return self.paths(organization, [source.inventory], private, env, depth + 1)
        if source.kind == "project":
            project = organization.projects.get(source.project)
            if project is None:
                raise InventoryFailed(f"There is no project “{source.project}”.")
            repository = source.repository or next(iter(project.repositories))
            path = self.files.files_of(organization.slug, project, repository) / source.path
            if not path.exists():
                raise InventoryFailed(f"The inventory {inventory.name} reads {source.path} "
                                      f"from {project.name}, which is not there; sync the "
                                      f"project first.")
            return [str(path)]
        folder = (self.config_root / inventory.folder).resolve()
        path   = (folder / source.files).resolve()
        # Never outside the inventory's own folder, through a link or otherwise.
        if not path.is_relative_to(folder) or path == folder:
            raise InventoryFailed(f"The source {source.name} of {inventory.name} is not in "
                                  f"its folder.")
        if not path.exists() or (path.is_dir() and not any(path.iterdir())):
            raise InventoryFailed(f"The inventory {inventory.name} has no hosts yet"
                                  + (f" in {source.files}." if source.files != HOSTS_FOLDER
                                     else "."))
        return [str(path)]

    def _filtered(self, organization: Organization, inventory: Inventory, index: int,
                  source: InventorySource, private: Path, env: dict[str, str],
                  depth: int) -> str:
        base    = self.paths(organization, [source.inventory], private, env, depth + 1)
        written = private / f"inventory-{inventory.slug}-{index}.yml"
        program = shutil.which("ansible-inventory") or "ansible-inventory"
        command = [program, "--list", "--export", "--yaml", "--limit", source.limit,
                   *(item for path in base for item in ("--inventory", path)),
                   "--output", str(written)]
        try:
            # A list, never a shell; the limit is passed as one argument.
            done = run_bounded(command, env=env, capture_output=True, text=True,
                                  timeout=FILTER_TIMEOUT_S, check=False, cwd=private)
        except subprocess.TimeoutExpired as error:
            raise InventoryFailed(f"Filtering {inventory.name} took too long.") from error
        if done.returncode != 0 or not written.is_file():
            said = (done.stderr.strip().splitlines() or ["ansible-inventory failed"])[-1][:300]
            raise InventoryFailed(f"The inventory {inventory.name} could not be filtered: {said}")
        written.chmod(0o600)
        return str(written)
