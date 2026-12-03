"""Inventories as a run sees them: the --inventory paths that stand for named inventories, and
the credentials their dynamic sources need.

An inventory of ``files`` is its own ``hosts/`` folder, which Ansible reads natively: static
hosts, ``group_vars/`` and ``host_vars/``, and dynamic source configs such as ``aws_ec2.yml``.
A ``source`` is a file in a project's repository. A ``combined`` inventory is each of its parts
given as another --inventory, which Ansible merges. A ``filtered`` one is written for each run
from ``ansible-inventory --list --export --limit``, so it holds just the matching hosts, with
their groups and variables.
"""

# =============================================================================
# Imports
# =============================================================================

import shutil
import subprocess

from pathlib import Path

from antsible.config.model import Inventory, Organization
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

def credentials_for(organization: Organization, names: tuple[str, ...] | list[str]) -> list[str]:
    """Every credential the named inventories need, through what they are made from, in order."""
    found: list[str] = []
    waiting, seen = list(names), set()
    while waiting:
        name = waiting.pop(0)
        inventory = organization.inventories.get(name)
        if inventory is None or name in seen:
            continue
        seen.add(name)
        found += [credential for credential in inventory.credentials if credential not in found]
        waiting += [*inventory.combine, *([inventory.base] if inventory.base else [])]
    return found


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
        if inventory.kind == "combined":
            return self.paths(organization, inventory.combine, private, env, depth + 1)
        if inventory.kind == "filtered":
            return [self._filtered(organization, inventory, private, env, depth)]
        if inventory.kind == "source":
            project = organization.projects[inventory.source["project"]]
            repository = inventory.source.get("repository", next(iter(project.repositories)))
            path = self.files.files_of(organization.slug, project, repository) \
                / inventory.source["path"]
            if not path.exists():
                raise InventoryFailed(f"The inventory {inventory.name} reads "
                                      f"{inventory.source['path']} from {project.name}, which "
                                      f"is not there; sync the project first.")
            return [str(path)]
        hosts = self.config_root / inventory.folder / HOSTS_FOLDER
        if not hosts.is_dir() or not any(hosts.iterdir()):
            raise InventoryFailed(f"The inventory {inventory.name} has no hosts yet.")
        return [str(hosts)]

    def _filtered(self, organization: Organization, inventory: Inventory, private: Path,
                  env: dict[str, str], depth: int) -> str:
        base    = self.paths(organization, [inventory.base], private, env, depth + 1)
        written = private / f"inventory-{inventory.slug}.yml"
        program = shutil.which("ansible-inventory") or "ansible-inventory"
        command = [program, "--list", "--export", "--yaml", "--limit", inventory.limit,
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
