"""Projects' files: where each project's playbooks are, keeping Git checkouts up to date, and
finding the playbooks in them.

A project in a Git repository is fetched into a checkout of its own in its organization's state
folder; one in a folder on the server is read where it is. Syncing runs in the background, one
at a time per project, and its outcome is kept on disk so it survives a restart.
"""

# =============================================================================
# Imports
# =============================================================================

import datetime
import json
import os
import threading

from dataclasses import asdict, dataclass
from pathlib     import Path
from typing      import Any

import yaml

from ansible_log_viewer.config.model import Project
from ansible_log_viewer.git_sync     import GitFailed, fetch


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
PLAY_KEYS        = frozenset({"hosts", "import_playbook", "ansible.builtin.import_playbook"})

NEVER    = "never"
SYNCING  = "syncing"
SYNCED   = "synced"
FAILED   = "failed"
IN_PLACE = "in place"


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
    """A playbook found in a project, with the names of its plays."""

    path : str
    plays: tuple[str, ...]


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
        root = yaml.compose(text, Loader=yaml.SafeLoader)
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


def _play_name(keys: dict[str, yaml.Node]) -> str:
    """A play's name, or what it imports when it is an import."""
    if "name" in keys:
        return _scalar(keys["name"])
    imported = keys.get("import_playbook") or keys.get("ansible.builtin.import_playbook")
    return f"(imports {_scalar(imported)})" if imported is not None else ""


# =============================================================================
# Core Logic
# =============================================================================

class ProjectFiles:
    """Every project's files, across organizations."""

    def __init__(self, state_dir: Path) -> None:
        self._root    = state_dir / ORGS_FOLDER
        self._lock    = threading.Lock()
        self._syncing : set[tuple[str, str]] = set()

    def _folder(self, organization: str, project: Project) -> Path:
        return self._root / organization / PROJECTS_FOLDER / project.slug

    def files_of(self, organization: str, project: Project) -> Path:
        """Where a project's files are: its checkout, or its folder on the server."""
        if "path" in project.repository:
            return Path(project.repository["path"])
        return self._folder(organization, project) / CHECKOUT_FOLDER

    def status(self, organization: str, project: Project) -> SyncStatus:
        """A project's last sync, or how it is read when it is not synced."""
        if "path" in project.repository:
            return SyncStatus(IN_PLACE)
        if (organization, project.slug) in self._syncing:
            return SyncStatus(SYNCING)
        try:
            saved = json.loads((self._folder(organization, project) / STATUS_NAME).read_text())
            return SyncStatus(**saved)
        except (OSError, ValueError, TypeError):
            return SyncStatus(NEVER)

    def sync(self, organization: str, project: Project) -> bool:
        """Start fetching a Git project in the background. False when one is already going."""
        key = (organization, project.slug)
        with self._lock:
            if key in self._syncing or "git" not in project.repository:
                return False
            self._syncing.add(key)
        thread = threading.Thread(target=self._sync, args=(organization, project), daemon=True,
                                  name=f"sync-{organization}-{project.slug}")
        thread.start()
        return True

    def _sync(self, organization: str, project: Project) -> None:
        folder = self._folder(organization, project)
        try:
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            fetched = fetch(project.repository["git"], project.repository.get("branch"),
                            folder / CHECKOUT_FOLDER)
            status  = SyncStatus(SYNCED, _now(), fetched.commit, fetched.subject, fetched.output)
        except (GitFailed, OSError) as error:
            status = SyncStatus(FAILED, _now(), message=str(error))
        finally:
            with self._lock:
                self._syncing.discard((organization, project.slug))
        path = folder / STATUS_NAME
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(asdict(status)))
        os.replace(temporary, path)

    def playbooks(self, organization: str, project: Project) -> list[Playbook]:
        """The playbooks at the top of a project and in its playbooks folder."""
        root  = self.files_of(organization, project)
        found : list[Playbook] = []
        for folder in PLAYBOOK_FOLDERS:
            place = root / folder
            if not place.is_dir():
                continue
            for path in sorted(place.iterdir()):
                if path.suffix not in YAML_SUFFIXES or not path.is_file():
                    continue
                if path.stat().st_size > MAX_PLAYBOOK or len(found) >= MAX_PLAYBOOKS:
                    continue
                plays = plays_of(path.read_text(encoding="utf-8", errors="replace"))
                if plays is not None:
                    found.append(Playbook(path.relative_to(root).as_posix(), plays))
        return found


def status_view(status: SyncStatus) -> dict[str, Any]:
    """A sync status as the page reads it."""
    return asdict(status)
