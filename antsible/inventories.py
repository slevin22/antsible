"""Inventories as a run sees them: the --inventory paths that stand for named inventories, and
the credentials their dynamic sources need.

An inventory is its sources in order, each one or more --inventory paths, which Ansible merges.
A ``files`` source is a folder or file of the inventory's own (``hosts/`` by default), which
Ansible reads natively: static hosts, ``group_vars/`` and ``host_vars/``, and dynamic source
configs such as ``aws_ec2.yml``. A ``project`` source is a file in a project's repository. An
``inventory`` source is another inventory's paths; with a ``limit`` it is written for each run
from ``ansible-inventory --list --export --limit``, so it holds just the matching hosts, with
their groups and variables. A ``rules`` source is a constructed plugin config of the inventory's
own, which works on the hosts the paths before it gave: it is always its own file's text (never a
saved listing), checked against inventory_rules' allowlist each time it is given and handed to
Ansible as checked.

Variables keep Ansible's precedence wherever a listing stands in for a source (a saved copy, a
filtered inventory): the listing holds only what the source itself says (read with Ansible's vars
plugins off), and its folder links to the source's own ``group_vars/`` and ``host_vars/``, which
Ansible reads beside it exactly as beside the source, ranked above the inventory's own variables.
Ansible is never started here except through ``ask``, which runs it where the read or the run
does (in its container).
"""

# =============================================================================
# Imports
# =============================================================================

import hashlib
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
from antsible.inventory_rules import rules_problems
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
# The folders Ansible's host_group_vars plugin reads beside an inventory source.
VARS_FOLDERS     = ("group_vars", "host_vars")
# A listing's own file in the folder that stands for a source.
LISTING_FILE     = "hosts.yml"
# Ansible's environment for a listing of what a source itself says: no vars plugins.
OWN_VARS_ONLY    = {"ANSIBLE_VARS_ENABLED": ""}

# Runs an Ansible command where it belongs (a read's or a run's container), never directly.
Ask = Callable[[list[str], dict[str, str]], subprocess.CompletedProcess[str]]


# =============================================================================
# Types
# =============================================================================

class InventoryFailed(HandoffFailed):
    """An inventory could not be given to a run. The message is safe to show."""


def ask_here(command: list[str], env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    """Run an Ansible command as a process, where runs themselves are processes (no Podman, or
    no image): the server's own way when there is no container to run it in."""
    return run_bounded(command, env=env, capture_output=True, text=True,
                       timeout=FILTER_TIMEOUT_S, check=False)


def definition_of(source: InventorySource) -> str:
    """A short digest of what a source is, so a saved listing of what it used to be is never
    taken for it."""
    said = [source.kind, source.files, source.project, source.repository, source.path,
            source.inventory, source.limit, *([source.rules] if source.rules else [])]
    return hashlib.sha256(json.dumps(said).encode()).hexdigest()[:16]


def vars_base(path: Path) -> Path:
    """Where Ansible looks for ``group_vars/`` and ``host_vars/`` beside an inventory source:
    in it when it is a folder, else beside it."""
    return path if path.is_dir() else path.parent


def stand_in(folder: Path, exported: dict[str, Any], bases: list[Path]) -> str:
    """Write ``folder`` to stand for a source: ``exported`` (what the source itself says) as its
    listing, and links to the ``group_vars/`` and ``host_vars/`` beside the source (``bases``,
    the first having them), which Ansible then reads as beside the source itself."""
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    listing = folder / LISTING_FILE
    listing.write_text(saved_as_yaml(exported))
    os.chmod(listing, 0o600)
    for name in VARS_FOLDERS:
        link = folder / name
        if link.is_symlink() or link.exists():
            continue
        # Linked, never copied: the files are read where they are, by Ansible in the run's
        # container, which sees only what it may.
        found = next((base / name for base in bases if (base / name).is_dir()), None)
        if found is not None:
            link.symlink_to(found, target_is_directory=True)
    return str(folder)


def hosts_in(listing: dict[str, Any]) -> set[str]:
    """Every host an ``ansible-inventory --list`` answer names."""
    found = set(listing.get("_meta", {}).get("hostvars", {}))
    for name, group in listing.items():
        if name != "_meta" and isinstance(group, dict):
            found |= set(group.get("hosts", []))
    return found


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
        self.saved_file: Callable[[str, str, InventorySource], Path] | None = None

    def paths(self, organization: Organization, names: tuple[str, ...] | list[str],
              private: Path, env: dict[str, str], depth: int = 0,
              use_saved: bool = False, saved_only: bool = False,
              ask: Ask = ask_here) -> list[str]:
        """The paths, in order. Filtered inventories are written into ``private``, using
        ``env`` (which carries the credentials) and ``ask`` (which runs Ansible where the read
        or the run does) to list what they filter. With ``use_saved`` (a run), each source read
        before is its saved listing, written into ``private``; with ``saved_only`` too, sources
        never read are left out rather than read."""
        if depth > DEPTH_LIMIT:
            raise InventoryFailed("Inventories are made from each other too deeply.")
        paths: list[str] = []
        for name in names:
            inventory = organization.inventories.get(name)
            if inventory is None:
                raise InventoryFailed(f"There is no inventory “{name}”.")
            if not inventory.sources and not saved_only:
                raise InventoryFailed(f"The inventory {inventory.name} has no sources.")
            paths += [path for index, source in enumerate(inventory.sources)
                      for path in self._source_paths(organization, inventory, index, source,
                                                     private, env, depth, use_saved,
                                                     saved_only, ask)]
        return paths

    def some_paths(self, organization: Organization, inventory: Inventory, names: list[str],
                   private: Path, env: dict[str, str], use_saved: bool = False,
                   saved_only: bool = False, ask: Ask = ask_here) -> list[str]:
        """The paths of some of an inventory's sources, those named, in the inventory's order:
        to read a rules source with the sources before it, or without it."""
        return [path for index, source in enumerate(inventory.sources) if source.name in names
                for path in self._source_paths(organization, inventory, index, source, private,
                                               env, 0, use_saved, saved_only, ask)]

    def source_paths(self, organization: Organization, inventory: Inventory, name: str,
                     private: Path, env: dict[str, str], use_saved: bool = False,
                     ask: Ask = ask_here) -> list[str]:
        """The paths of one source of an inventory, to read it by itself."""
        for index, source in enumerate(inventory.sources):
            if source.name == name:
                return self._source_paths(organization, inventory, index, source, private,
                                          env, 0, use_saved, False, ask)
        raise InventoryFailed(f"The inventory {inventory.name} has no source “{name}”.")

    def _source_paths(self, organization: Organization, inventory: Inventory, index: int,
                      source: InventorySource, private: Path, env: dict[str, str],
                      depth: int, use_saved: bool = False, saved_only: bool = False,
                      ask: Ask = ask_here) -> list[str]:
        if source.kind == "inventory" and source.limit:
            base = self.paths(organization, [source.inventory], private, env, depth + 1,
                              use_saved, saved_only, ask)
            return self._filtered(inventory, index, source, base, private, env, ask) \
                if base else []
        if source.kind == "inventory":
            return self.paths(organization, [source.inventory], private, env, depth + 1,
                              use_saved, saved_only, ask)
        if source.kind == "rules":
            # Always the file itself, never a saved listing: the plugin works on the hosts the
            # paths before it gave, saved or not.
            return [self._rules(inventory, index, source, private)]
        saved = self._saved(organization, inventory, index, source, private) \
            if use_saved else None
        if saved is not None:
            return [saved]
        if saved_only:
            return []
        return [str(self._origin(organization, inventory, source, strict=True))]

    def _origin(self, organization: Organization, inventory: Inventory,
                source: InventorySource, strict: bool = False) -> Path | None:
        """Where a ``files`` or ``project`` source is. ``strict`` raises InventoryFailed when it
        is not there (or has nothing in it); otherwise it is None then."""
        def fail(message: str) -> None:
            if strict:
                raise InventoryFailed(message)
        if source.kind == "project":
            project = organization.projects.get(source.project)
            if project is None:
                fail(f"There is no project “{source.project}”.")
                return None
            repository = source.repository or next(iter(project.repositories))
            path = self.files.files_of(organization.slug, project, repository) / source.path
            if not path.exists():
                fail(f"The inventory {inventory.name} reads {source.path} from {project.name}, "
                     f"which is not there; sync the project first.")
                return None
            return path
        folder = (self.config_root / inventory.folder).resolve()
        path   = (folder / source.files).resolve()
        # Never outside the inventory's own folder, through a link or otherwise.
        if not path.is_relative_to(folder) or path == folder:
            fail(f"The source {source.name} of {inventory.name} is not in its folder.")
            return None
        if not path.exists() or (path.is_dir() and not any(path.iterdir())):
            fail(f"The inventory {inventory.name} has no hosts yet"
                 + (f" in {source.files}." if source.files != HOSTS_FOLDER else "."))
            return None
        return path

    def _rules(self, inventory: Inventory, index: int, source: InventorySource,
               private: Path) -> str:
        """A rules source's file as checked: its text, if it is in the inventory's folder and
        every expression in it is on the allowlist, written into ``private`` for Ansible to read,
        so what Ansible reads is what was checked; else InventoryFailed says why. Checked here
        as well as in the config, since the file can change between the two."""
        folder = (self.config_root / inventory.folder).resolve()
        path   = (folder / source.rules).resolve()
        if not path.is_relative_to(folder) or not path.is_file():
            raise InventoryFailed(f"The rules of {source.name} in {inventory.name} are not a "
                                  f"file in its folder.")
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as error:
            raise InventoryFailed(f"The rules of {source.name} in {inventory.name} cannot be "
                                  f"read.") from error
        problems = rules_problems(text)
        if problems:
            raise InventoryFailed(f"The rules of {source.name} in {inventory.name} are refused: "
                                  f"{problems[0]}")
        checked = private / f"rules-{inventory.slug}-{index}.yml"
        checked.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        checked.write_text(text, encoding="utf-8")
        os.chmod(checked, 0o600)
        return str(checked)

    def _saved(self, organization: Organization, inventory: Inventory, index: int,
               source: InventorySource, private: Path) -> str | None:
        """A source's saved listing as a folder in ``private`` that stands for it (see
        stand_in), or None when it has none: its hosts as last read, without running its
        plugin or reading its inventory files again."""
        if self.saved_file is None:
            return None
        found = self.saved_file(organization.slug, inventory.slug, source)
        try:
            exported = json.loads(found.read_text())
        except (OSError, ValueError):
            return None
        if not isinstance(exported, dict):
            return None
        origin = self._origin(organization, inventory, source)
        return stand_in(private / f"saved-{inventory.slug}-{index}", exported,
                        [vars_base(origin)] if origin is not None else [])

    def _filtered(self, inventory: Inventory, index: int, source: InventorySource,
                  base: list[str], private: Path, env: dict[str, str], ask: Ask) -> list[str]:
        """Folders standing for the hosts of ``base`` that match the source's limit: one per
        base path, each with the matching hosts and what the base itself says of them, and the
        ``group_vars/`` and ``host_vars/`` beside that base path, so Ansible ranks every
        variable as it would reading ``base`` with ``--limit``."""
        listed  = private / f"inventory-{inventory.slug}-{index}.json"
        program = shutil.which("ansible-inventory") or "ansible-inventory"
        # As JSON, which keeps what Ansible marked unsafe; its own YAML output does not.
        command = [program, "--list", "--export", "--limit", source.limit,
                   *(item for path in base for item in ("--inventory", path)),
                   "--output", str(listed)]
        try:
            # A list, never a shell; the limit is passed as one argument.
            done = ask(command, {**env, **OWN_VARS_ONLY})
        except subprocess.TimeoutExpired as error:
            raise InventoryFailed(f"Filtering {inventory.name} took too long.") from error
        if done.returncode != 0 or not listed.is_file():
            said = (done.stderr.strip().splitlines() or ["ansible-inventory failed"])[-1][:300]
            raise InventoryFailed(f"The inventory {inventory.name} could not be filtered: {said}")
        try:
            exported = json.loads(listed.read_text())
        except ValueError as error:
            raise InventoryFailed(f"The inventory {inventory.name} could not be filtered: "
                                  f"Ansible's listing could not be read.") from error
        finally:
            listed.unlink(missing_ok=True)
        # The same listing beside each base path's variables, in the base's order: Ansible's
        # vars plugins read each source's folders in turn, later ones ranked higher.
        return [stand_in(private / f"inventory-{inventory.slug}-{index}-{at}", exported,
                         [vars_base(Path(path))])
                for at, path in enumerate(base)]
