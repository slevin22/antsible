"""The tags a playbook offers, read from its files without running anything and without an
inventory: the plays', tasks', blocks' and handlers' tags, those of roles' tasks in the
repository's ``roles/`` folder, and of tasks files it imports or includes by a plain relative
path. Anything it cannot follow (a path built from a variable, a role from a collection) is
left out and said so in ``complete``: the answer is then a floor, never a guess.
"""

# =============================================================================
# Imports
# =============================================================================

from pathlib import Path
from typing  import Any

import yaml

from antsible.projects import within


# =============================================================================
# Constants
# =============================================================================

MAX_FILE_BYTES = 512 * 1024
MAX_DEPTH      = 12
MAX_FILES      = 200
TASK_LISTS     = ("tasks", "pre_tasks", "post_tasks", "handlers", "block", "rescue", "always")
INCLUDES       = ("import_tasks", "include_tasks", "ansible.builtin.import_tasks",
                  "ansible.builtin.include_tasks")
SUFFIXES       = (".yml", ".yaml")
# Tasks that load a role by name.
ROLE_TASKS     = ("include_role", "import_role", "ansible.builtin.include_role",
                  "ansible.builtin.import_role")


# =============================================================================
# Helpers
# =============================================================================

class _Loader(yaml.SafeLoader):
    """Reads Ansible's own tags (!vault, !unsafe) as plain text: nothing is constructed."""


_Loader.add_multi_constructor("!", lambda loader, _tag, node: loader.construct_scalar(node)
                              if isinstance(node, yaml.ScalarNode) else None)


def _read(path: Path) -> Any:
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return None
        return yaml.load(path.read_text(encoding="utf-8", errors="replace"), Loader=_Loader)  # noqa: S506
    except (OSError, yaml.YAMLError):
        return None


def _listed(value: Any) -> list[str]:
    """A ``tags`` value as names: one, or a list, or a comma-separated string."""
    if isinstance(value, str):
        return [name.strip() for name in value.split(",") if name.strip()]
    if isinstance(value, list):
        return [name for item in value for name in _listed(item)]
    return []


# =============================================================================
# Core Logic
# =============================================================================

class _Collector:
    def __init__(self, root: Path) -> None:
        self.root     = root
        self.tags     : set[str] = set()
        # Each play's ``hosts`` as written, in play order.
        self.patterns : list[Any] = []
        self.complete = True
        self.files    = 0
        # Each role met, in order: its name and its folder in the repository, or None for one
        # that is not there (from a collection, or named from a variable).
        self.roles    : dict[str, Path | None] = {}

    def unsure(self, value: Any) -> bool:
        """A name that is built from a variable cannot be followed."""
        if isinstance(value, str) and "{{" not in value and "{%" not in value:
            return False
        self.complete = False
        return True

    def tasks_file(self, base: Path, name: Any, depth: int) -> None:
        if self.unsure(name):
            return
        found = (base / str(name)).resolve()
        if not within(self.root, found) or found.suffix not in SUFFIXES or not found.is_file() \
                or depth > MAX_DEPTH or self.files >= MAX_FILES:
            self.complete = False
            return
        self.files += 1
        self.task_list(_read(found), found.parent, depth + 1)

    def task_list(self, items: Any, base: Path, depth: int) -> None:
        if not isinstance(items, list):
            return
        for item in items:
            if not isinstance(item, dict):
                continue
            self.tags.update(_listed(item.get("tags")))
            for key in TASK_LISTS:
                self.task_list(item.get(key), base, depth)
            for key in INCLUDES:
                if key in item:
                    target = item[key]
                    self.tasks_file(base, target.get("file") if isinstance(target, dict)
                                    else target, depth)
            for key in ROLE_TASKS:
                if isinstance(item.get(key), dict):
                    self.role(item[key], depth + 1)

    def role(self, entry: Any, depth: int) -> None:
        name = entry.get("role") or entry.get("name") if isinstance(entry, dict) else entry
        if isinstance(entry, dict):
            self.tags.update(_listed(entry.get("tags")))
        if name is None or depth > MAX_DEPTH:
            return
        if self.unsure(name) or ("." in str(name) and "/" not in str(name)):
            # A role from a collection (a dotted name) is not in the repository.
            self.roles.setdefault(str(name), None)
            self.complete = False
            return
        if str(name) in self.roles:
            return
        home = (self.root / "roles" / str(name)).resolve()
        if not within(self.root, home) or not home.is_dir():
            self.roles[str(name)] = None
            self.complete = False
            return
        self.roles[str(name)] = home
        folder = home / "tasks"
        for candidate in ("main.yml", "main.yaml"):
            if (folder / candidate).is_file():
                self.tasks_file(folder, candidate, depth)
                break
        else:
            self.complete = False
        # The roles it depends on (meta/main.yml) load with it.
        for candidate in ("main.yml", "main.yaml"):
            meta = home / "meta" / candidate
            if meta.is_file():
                found = _read(meta)
                for dependency in (found.get("dependencies") or []) if isinstance(found, dict) \
                        else []:
                    self.role(dependency, depth + 1)
                break

    def play(self, play: Any, base: Path) -> None:
        if not isinstance(play, dict):
            return
        if "import_playbook" in play or "ansible.builtin.import_playbook" in play:
            target = play.get("import_playbook") or play.get("ansible.builtin.import_playbook")
            self.playbook(base, target)
            return
        self.patterns.append(play.get("hosts"))
        self.tags.update(_listed(play.get("tags")))
        for key in TASK_LISTS:
            self.task_list(play.get(key), base, 0)
        for entry in play.get("roles") or []:
            self.role(entry, 0)

    def playbook(self, base: Path, name: Any) -> None:
        if self.unsure(name):
            return
        found = (base / str(name)).resolve()
        if not within(self.root, found) or not found.is_file() or self.files >= MAX_FILES:
            self.complete = False
            return
        self.files += 1
        plays = _read(found)
        if isinstance(plays, list):
            for play in plays:
                self.play(play, found.parent)


def playbook_parts(root: Path, path: str) -> tuple[list[Any], list[str], bool]:
    """The plays' ``hosts`` patterns as written, the tags (first seen first), and whether every
    file the playbook pulls in could be followed."""
    collector = _Collector(root.resolve())
    collector.playbook(root.resolve(), path)
    return collector.patterns, sorted(collector.tags), collector.complete


def playbook_roles(root: Path, path: str) -> dict[str, Path | None]:
    """The roles a playbook loads (its plays' roles, include_role and import_role, and their
    dependencies), in order: each name with its folder under ``root``'s roles/, or None for one
    that is not in the repository."""
    collector = _Collector(root.resolve())
    collector.playbook(root.resolve(), path)
    return collector.roles


def playbook_tags(root: Path, path: str) -> dict[str, Any]:
    """The tags of the playbook at ``path`` under ``root``, sorted, and whether every file it
    pulls in could be followed."""
    _, tags, complete = playbook_parts(root, path)
    return {"tags": tags, "complete": complete}


__all__ = ["playbook_parts", "playbook_roles", "playbook_tags"]
