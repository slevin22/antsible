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

import json
import os
import shutil
import subprocess

from collections.abc import Callable
from pathlib         import Path
from typing          import Any

import yaml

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
# How ``ansible-inventory --list`` marks a value never to template, and an encrypted one.
UNSAFE_KEY       = "__ansible_unsafe"
VAULT_KEY        = "__ansible_vault"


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


def made_from(organization: Organization, names: tuple[str, ...] | list[str]) -> list[str]:
    """The named inventories and every inventory they filter or combine, each once, in order."""
    return _gathered(organization, names, lambda inventory: (inventory.slug,))


def collections_for(organization: Organization, names: tuple[str, ...] | list[str]) -> list[str]:
    """Every library collection the named inventories need, through what they are made from."""
    return _gathered(organization, names, lambda inventory: inventory.collections)


class _Unsafe(str):
    """A value Ansible marked unsafe (never templated), written back as !unsafe."""


class _Vault(str):
    """A vault-encrypted value, written back as !vault."""


class _SavedDumper(yaml.SafeDumper):
    """Writes a saved listing as a YAML inventory, its markings as Ansible's own tags."""


_SavedDumper.add_representer(_Unsafe, lambda dumper, value: dumper.represent_scalar(
    "!unsafe", str(value)))
_SavedDumper.add_representer(_Vault, lambda dumper, value: dumper.represent_scalar(
    "!vault", str(value), style="|"))


def _marked(value: Any) -> Any:
    """A listing value with Ansible's JSON markings ({"__ansible_unsafe": …}, {"__ansible_vault":
    …}) turned into values written with their YAML tags."""
    if isinstance(value, dict):
        if set(value) == {UNSAFE_KEY}:
            return _Unsafe(value[UNSAFE_KEY])
        if set(value) == {VAULT_KEY}:
            return _Vault(value[VAULT_KEY])
        return {key: _marked(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_marked(item) for item in value]
    return value


def saved_as_yaml(exported: dict[str, Any]) -> str:
    """A saved ``ansible-inventory --list --export`` listing as a YAML inventory a run reads in
    place of its source: each group with its hosts, children and variables, each host's own
    variables once, and what Ansible marked unsafe or encrypted kept so."""
    host_vars = exported.get("_meta", {}).get("hostvars", {})
    written: set[str] = set()
    groups: dict[str, Any] = {}
    for name, group in exported.items():
        if name == "_meta" or not isinstance(group, dict):
            continue
        entry: dict[str, Any] = {}
        hosts = {}
        for host in group.get("hosts", []):
            hosts[host] = _marked(host_vars.get(host, {})) if host not in written else {}
            written.add(host)
        if hosts:
            entry["hosts"] = hosts
        if group.get("children"):
            entry["children"] = {child: {} for child in group["children"]}
        if group.get("vars"):
            entry["vars"] = _marked(group["vars"])
        groups[name] = entry
    return yaml.dump(groups, Dumper=_SavedDumper, sort_keys=False, allow_unicode=True)


class InventoryPaths:
    """Works out the --inventory paths for named inventories."""

    def __init__(self, config_root: Path, files: ProjectFiles) -> None:
        self.config_root = config_root
        self.files       = files
        # Where a source's listing is saved when read (InventoryStore.saved_file), for runs.
        self.saved_file: Callable[[str, str, str], Path] | None = None

    def paths(self, organization: Organization, names: tuple[str, ...] | list[str],
              private: Path, env: dict[str, str], depth: int = 0,
              use_saved: bool = False) -> list[str]:
        """The paths, in order. Filtered inventories are written into ``private``, using
        ``env`` (which carries the credentials) to read what they filter. With ``use_saved``
        (a run), each source read before is its saved listing, written into ``private``."""
        if depth > DEPTH_LIMIT:
            raise InventoryFailed("Inventories are made from each other too deeply.")
        paths: list[str] = []
        for name in names:
            inventory = organization.inventories.get(name)
            if inventory is None:
                raise InventoryFailed(f"There is no inventory “{name}”.")
            paths += self._paths_of(organization, inventory, private, env, depth, use_saved)
        return paths

    def _paths_of(self, organization: Organization, inventory: Inventory, private: Path,
                  env: dict[str, str], depth: int, use_saved: bool = False) -> list[str]:
        return [path for index, source in enumerate(inventory.sources)
                for path in self._source_paths(organization, inventory, index, source, private,
                                               env, depth, use_saved)]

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
                      depth: int, use_saved: bool = False) -> list[str]:
        if source.kind == "inventory" and source.limit:
            return [self._filtered(organization, inventory, index, source, private, env, depth,
                                   use_saved)]
        if source.kind == "inventory":
            return self.paths(organization, [source.inventory], private, env, depth + 1,
                              use_saved)
        saved = self._saved(organization, inventory, index, source, private) \
            if use_saved else None
        if saved is not None:
            return [saved]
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

    def _saved(self, organization: Organization, inventory: Inventory, index: int,
               source: InventorySource, private: Path) -> str | None:
        """A source's saved listing as a YAML inventory in ``private``, or None when it has
        none: its hosts as last read, without running its plugin or reading its files again."""
        if self.saved_file is None:
            return None
        found = self.saved_file(organization.slug, inventory.slug, source.name)
        try:
            exported = json.loads(found.read_text())
        except (OSError, ValueError):
            return None
        written = private / f"saved-{inventory.slug}-{index}.yml"
        written.write_text(saved_as_yaml(exported))
        os.chmod(written, 0o600)
        return str(written)

    def _filtered(self, organization: Organization, inventory: Inventory, index: int,
                  source: InventorySource, private: Path, env: dict[str, str],
                  depth: int, use_saved: bool = False) -> str:
        base    = self.paths(organization, [source.inventory], private, env, depth + 1,
                             use_saved)
        written = private / f"inventory-{inventory.slug}-{index}.yml"
        listed  = private / f"inventory-{inventory.slug}-{index}.json"
        program = shutil.which("ansible-inventory") or "ansible-inventory"
        # As JSON, which keeps what Ansible marked unsafe; its own YAML output does not.
        command = [program, "--list", "--export", "--limit", source.limit,
                   *(item for path in base for item in ("--inventory", path)),
                   "--output", str(listed)]
        try:
            # A list, never a shell; the limit is passed as one argument.
            done = run_bounded(command, env=env, capture_output=True, text=True,
                                  timeout=FILTER_TIMEOUT_S, check=False, cwd=private)
        except subprocess.TimeoutExpired as error:
            raise InventoryFailed(f"Filtering {inventory.name} took too long.") from error
        if done.returncode != 0 or not listed.is_file():
            said = (done.stderr.strip().splitlines() or ["ansible-inventory failed"])[-1][:300]
            raise InventoryFailed(f"The inventory {inventory.name} could not be filtered: {said}")
        try:
            written.write_text(saved_as_yaml(json.loads(listed.read_text())))
        except ValueError as error:
            raise InventoryFailed(f"The inventory {inventory.name} could not be filtered: "
                                  f"Ansible's listing could not be read.") from error
        finally:
            listed.unlink(missing_ok=True)
        written.chmod(0o600)
        return str(written)
