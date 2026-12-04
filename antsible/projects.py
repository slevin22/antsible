"""Projects' files: where each project's playbooks are, keeping Git checkouts up to date, and
finding the playbooks in them.

A project has one or more repositories. Each in Git is fetched into a checkout of its own in
its organization's state folder; each in a folder on the server is read where it is. Syncing a
project fetches all of its Git repositories in the background, one project at a time, and each
repository's outcome is kept on disk so it survives a restart.
"""

# =============================================================================
# Imports
# =============================================================================

import datetime
import json
import os
import re
import threading
import time

from dataclasses import asdict, dataclass
from pathlib     import Path
from typing      import Any

import yaml

from antsible.config.model import Project
from antsible.git_sync     import GitFailed, fetch


# =============================================================================
# Constants
# =============================================================================

ORGS_FOLDER      = "orgs"
PROJECTS_FOLDER  = "projects"
CHECKOUT_FOLDER  = "checkout"
STATUS_NAME      = "sync.json"
PLAYBOOK_FOLDERS = ("", "playbooks")
YAML_SUFFIXES    = (".yml", ".yaml")
MAX_PLAYBOOKS    = 200
MAX_PLAYBOOK     = 1024 * 1024
SYNC_WAIT_S      = 0.5
PLAY_KEYS        = frozenset({"hosts", "import_playbook", "ansible.builtin.import_playbook"})
# Inventory files offered for a project: found this deep, at most this many, by these signs.
INVENTORY_DEPTH  = 3
MAX_INVENTORIES  = 100
INVENTORY_NAMES  = frozenset({"hosts", "inventory"})
INVENTORY_DIRS   = frozenset({"inventory", "inventories", "hosts"})
SKIPPED_DIRS     = frozenset({"roles", "collections", "group_vars", "host_vars", "files",
                              "templates", "tasks", "handlers", "vars", "defaults", "meta",
                              "node_modules"})
# How a YAML inventory starts: its all: group, or an inventory plugin's settings.
INVENTORY_START  = re.compile(r"^(?:all|plugin)\s*:", re.MULTILINE)

NEVER    = "never"
SYNCING  = "syncing"
SYNCED   = "synced"
FAILED   = "failed"
IN_PLACE = "in place"
# A folder on the server that is not there, or that the antsible user may not read.
MISSING  = "missing"
NO_FOLDER = ("The folder is not there, or the antsible user cannot read it. Check the path in "
             "the project's settings, and that the antsible user may open every folder above it.")


# =============================================================================
# Types
# =============================================================================

@dataclass(frozen=True)
class SyncStatus:
    """A project's last sync, as shown on its page."""

    state  : str
    at     : str        = ""
    commit : str        = ""
    subject: str        = ""
    message: str        = ""


@dataclass(frozen=True)
class Playbook:
    """A playbook found in one of a project's repositories, with the names of its plays."""

    repository: str
    path      : str
    plays     : tuple[str, ...]


# =============================================================================
# Helpers
# =============================================================================

def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def _scalar(node: yaml.Node) -> str:
    return node.value if isinstance(node, yaml.ScalarNode) else ""


def plays_of(text: str) -> tuple[str, ...] | None:
    """The play names of a playbook, or ``None`` when the text is not a playbook.

    The YAML is composed, never constructed, so nothing in it runs and Ansible's own tags (such
    as ``!vault``) are fine.
    """
    try:
        root = yaml.compose(text, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
    except yaml.YAMLError:
        return None
    if not isinstance(root, yaml.SequenceNode) or not root.value:
        return None
    names = []
    for item in root.value:
        if not isinstance(item, yaml.MappingNode):
            return None
        keys = {_scalar(key): value for key, value in item.value}
        if not PLAY_KEYS & keys.keys():
            return None
        names.append(_play_name(keys))
    return tuple(names)


# Parsed plays by (path, change time, size): a playbook is read again only when it changed.
_PLAYS: dict[tuple[str, int, int], tuple[str, ...] | None] = {}
_PLAYS_LOCK = threading.Lock()
MAX_CACHED_PLAYBOOKS = 4000


def _plays_cached(path: Path) -> tuple[str, ...] | None:
    status = path.stat()
    key    = (str(path), status.st_mtime_ns, status.st_size)
    with _PLAYS_LOCK:
        if key in _PLAYS:
            return _PLAYS[key]
    plays = plays_of(path.read_text(encoding="utf-8", errors="replace"))
    with _PLAYS_LOCK:
        if len(_PLAYS) >= MAX_CACHED_PLAYBOOKS:
            for old in list(_PLAYS)[:len(_PLAYS) // 2]:
                del _PLAYS[old]
        _PLAYS[key] = plays
    return plays


def _play_name(keys: dict[str, yaml.Node]) -> str:
    """A play's name, or what it imports when it is an import."""
    if "name" in keys:
        return _scalar(keys["name"])
    imported = keys.get("import_playbook") or keys.get("ansible.builtin.import_playbook")
    return f"(imports {_scalar(imported)})" if imported is not None else ""



def within(root: Path, path: Path) -> bool:
    """Whether ``path``, links followed, is still inside the repository at ``root``. A link
    that leaves it (into another organization's checkout, or anywhere on the server) is not."""
    try:
        return path.resolve().is_relative_to(root.resolve())
    except (OSError, RuntimeError):
        return False

def _looks_like_inventory(path: Path, in_inventory_folder: bool) -> bool:
    if path.suffix == ".ini" or path.stem in INVENTORY_NAMES:
        return True
    if path.suffix not in YAML_SUFFIXES:
        return in_inventory_folder and not path.suffix
    if in_inventory_folder:
        return True
    try:
        with path.open(encoding="utf-8", errors="replace") as handle:
            head = handle.read(4096)
    except OSError:
        return False
    return INVENTORY_START.search(head) is not None


def _inventories_in(root: Path, room: int) -> list[str]:
    """Inventory-looking files under ``root``, shallow ones first, never through a link out."""
    found: list[str] = []
    waiting = [(root, 0, False)]
    while waiting and len(found) < room:
        folder, depth, in_inventory_folder = waiting.pop(0)
        try:
            entries = sorted(folder.iterdir())
        except OSError:
            continue
        for path in entries:
            if path.name.startswith(".") or not within(root, path):
                continue
            if path.is_dir():
                if depth < INVENTORY_DEPTH and path.name not in SKIPPED_DIRS:
                    waiting.append((path, depth + 1,
                                    in_inventory_folder or path.name in INVENTORY_DIRS))
            elif path.is_file() and _looks_like_inventory(path, in_inventory_folder):
                found.append(path.relative_to(root).as_posix())
                if len(found) >= room:
                    break
    return found


# =============================================================================
# Core Logic
# =============================================================================

class ProjectFiles:
    """Every project's files, across organizations, one checkout per Git repository."""

    def __init__(self, state_dir: Path) -> None:
        self._root    = state_dir / ORGS_FOLDER
        self._lock    = threading.Lock()
        self._syncing : set[tuple[str, str]] = set()

    def _folder(self, organization: str, project: Project) -> Path:
        return self._root / organization / PROJECTS_FOLDER / project.slug

    def files_of(self, organization: str, project: Project, repository: str) -> Path:
        """Where one repository's files are: its checkout, or its folder on the server."""
        source = project.repositories[repository]
        if "path" in source:
            return Path(source["path"])
        return self._folder(organization, project) / CHECKOUT_FOLDER / repository

    def roots(self, organization: str, project: Project) -> dict[str, Path]:
        """Every repository of a project, by name, with where its files are."""
        return {name: self.files_of(organization, project, name) for name in project.repositories}

    def status(self, organization: str, project: Project, repository: str) -> SyncStatus:
        """One repository's last sync, or how it is read when it is not synced."""
        if "path" in project.repositories[repository]:
            folder = self.files_of(organization, project, repository)
            if folder.is_dir():
                return SyncStatus(IN_PLACE)
            return SyncStatus(MISSING, message=NO_FOLDER)
        if (organization, project.slug) in self._syncing:
            return SyncStatus(SYNCING)
        path = self._folder(organization, project) / f"{repository}.{STATUS_NAME}"
        try:
            return SyncStatus(**json.loads(path.read_text()))
        except (OSError, ValueError, TypeError):
            return SyncStatus(NEVER)

    def has_git(self, project: Project) -> bool:
        """Whether any of a project's repositories is fetched from Git."""
        return any("git" in source for source in project.repositories.values())

    def sync(self, organization: str, project: Project) -> bool:
        """Start fetching every Git repository of a project, in the background, one after
        another. False when a sync of this project is already going or it has none."""
        key = (organization, project.slug)
        with self._lock:
            if key in self._syncing or not self.has_git(project):
                return False
            self._syncing.add(key)
        thread = threading.Thread(target=self._sync, args=(organization, project), daemon=True,
                                  name=f"sync-{organization}-{project.slug}")
        thread.start()
        return True

    def sync_and_wait(self, organization: str, project: Project) -> str:
        """Fetch a project's Git repositories now, for a workflow step. Waits for a sync already
        going. Returns why it failed, or an empty text when every repository is current."""
        key = (organization, project.slug)
        while True:
            with self._lock:
                if key not in self._syncing:
                    self._syncing.add(key)
                    break
            time.sleep(SYNC_WAIT_S)
        self._sync(organization, project)
        failed = [f"{name}: {status.message}" for name in project.repositories
                  if (status := self.status(organization, project, name)).state == FAILED]
        return "; ".join(failed)

    def _sync(self, organization: str, project: Project) -> None:
        folder = self._folder(organization, project)
        try:
            for name, source in project.repositories.items():
                if "git" in source:
                    self._save(folder, name, self._fetch_one(folder, name, source))
        finally:
            with self._lock:
                self._syncing.discard((organization, project.slug))

    @staticmethod
    def _fetch_one(folder: Path, name: str, source: dict[str, Any]) -> SyncStatus:
        try:
            (folder / CHECKOUT_FOLDER).mkdir(mode=0o700, parents=True, exist_ok=True)
            fetched = fetch(source["git"], source.get("branch"), folder / CHECKOUT_FOLDER / name)
        except (GitFailed, OSError) as error:
            return SyncStatus(FAILED, _now(), message=str(error))
        return SyncStatus(SYNCED, _now(), fetched.commit, fetched.subject, fetched.output)

    @staticmethod
    def _save(folder: Path, name: str, status: SyncStatus) -> None:
        path      = folder / f"{name}.{STATUS_NAME}"
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(asdict(status)))
        os.replace(temporary, path)

    def playbooks(self, organization: str, project: Project) -> list[Playbook]:
        """The playbooks at the top of each repository and in its playbooks folder."""
        found : list[Playbook] = []
        for name, root in self.roots(organization, project).items():
            # Where the repository's layout says, as well as where Antsible looks.
            mapped = project.repositories.get(name, {}).get("layout", {}).get("playbooks", [])
            for folder in dict.fromkeys([*PLAYBOOK_FOLDERS, *mapped]):
                place = root / folder
                if place.is_dir() and within(root, place):
                    found += self._playbooks_in(name, root, place, MAX_PLAYBOOKS - len(found))
        return found

    def inventory_files(self, organization: str, project: Project) -> list[dict[str, str]]:
        """Files in a project's repositories that look like inventories, to offer where an
        inventory file is chosen: INI files, files named hosts or inventory, files in an
        inventory folder, and YAML that starts with all: or plugin:."""
        found: list[dict[str, str]] = []
        for name, root in self.roots(organization, project).items():
            if root.is_dir():
                found += [{"repository": name, "path": path}
                          for path in _inventories_in(root, MAX_INVENTORIES - len(found))]
        return found

    @staticmethod
    def _playbooks_in(repository: str, root: Path, place: Path, room: int) -> list[Playbook]:
        found : list[Playbook] = []
        for path in sorted(place.iterdir()):
            if len(found) >= room:
                break
            if path.suffix not in YAML_SUFFIXES or not path.is_file() or not within(root, path):
                continue
            if path.stat().st_size > MAX_PLAYBOOK:
                continue
            plays = _plays_cached(path)
            if plays is not None:
                found.append(Playbook(repository, path.relative_to(root).as_posix(), plays))
        return found


def status_view(status: SyncStatus) -> dict[str, Any]:
    """A sync status as the page reads it."""
    return asdict(status)
