"""Reading how an existing Ansible repository is laid out, so a project can use it as it is (a
``layout:`` mapping on the repository) or be moved into Antsible's layout (playbooks at the top
or in playbooks/, roles/ and collections/ at the top).

The scan only reads: folders a few levels deep, YAML files small enough to be playbooks, and the
repository's ansible.cfg for where it says inventories, roles and collections are. It never
follows a link out of the repository.
"""

# =============================================================================
# Imports
# =============================================================================

import configparser
import copy
import os
import shlex
import threading
import time

from pathlib import Path
from typing  import Any

from antsible.projects import plays_of, within


# =============================================================================
# Constants
# =============================================================================

MAX_DEPTH     = 4
MAX_FILES     = 4000
MAX_PLAYBOOK  = 512 * 1024
YAML          = (".yml", ".yaml")
SKIPPED       = {".git", "node_modules", ".venv", "venv", "__pycache__", ".tox", "collections"}
INVENTORY_NAMES = {"hosts", "hosts.ini", "hosts.yml", "hosts.yaml", "inventory", "inventory.ini",
                   "inventory.yml", "inventory.yaml"}
TOP_PLAYBOOKS = ("", "playbooks")
# A repository's scan is kept this long, and only while its top folder and its Git index (which
# every sync rewrites) are unchanged, so the Layout panel asked again and again reads the
# repository once. A hand edit deep in a folder on the server shows within SCAN_KEPT_S.
SCAN_KEPT_S   = 30
SCANS_KEPT    = 64
_scans: dict[str, tuple[float, tuple[int, ...], dict[str, Any]]] = {}
_scans_lock   = threading.Lock()


# =============================================================================
# Helpers
# =============================================================================

def _walk(root: Path) -> list[tuple[Path, list[str], list[str]]]:
    """Folders and files to MAX_DEPTH, never through a link, skipping tool folders."""
    found, count = [], 0
    for place, folders, files in os.walk(root, followlinks=False):
        here = Path(place)
        depth = len(here.relative_to(root).parts)
        folders[:] = sorted(name for name in folders
                            if name not in SKIPPED and not (here / name).is_symlink()
                            and depth < MAX_DEPTH)
        found.append((here, folders, sorted(files)))
        count += len(files)
        if count > MAX_FILES:
            break
    return found


def _is_role(folder: Path) -> bool:
    return (folder / "tasks").is_dir() or (folder / "meta" / "main.yml").is_file()


def _cfg(root: Path) -> dict[str, list[str]]:
    """Where the repository's ansible.cfg says inventories, roles and collections are, inside
    the repository."""
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    if not within(root, root / "ansible.cfg"):
        return {}
    try:
        parser.read_string((root / "ansible.cfg").read_text(encoding="utf-8", errors="replace"))
    except (OSError, configparser.Error):
        return {}
    said: dict[str, list[str]] = {}
    for option, name in (("inventory", "inventories"), ("roles_path", "roles"),
                         ("collections_path", "collections"),
                         ("collections_paths", "collections")):
        value = parser.get("defaults", option, fallback="")
        inside = [item.strip().removeprefix("./") for item in value.replace(",", ":").split(":")
                  if item.strip() and not item.strip().startswith(("/", "~", "$"))
                  and ".." not in Path(item.strip()).parts]
        if inside:
            said.setdefault(name, []).extend(inside)
    return said


# =============================================================================
# Core logic
# =============================================================================

def scan(root: Path) -> dict[str, Any]:
    """``scan_now``'s answer, kept a short while for a repository whose top folder is unchanged."""
    try:
        index   = root / ".git" / "index"
        changed = (root.stat().st_mtime_ns,
                   index.stat().st_mtime_ns if index.is_file() else 0)
    except OSError:
        return scan_now(root)
    key, now = str(root), time.monotonic()
    with _scans_lock:
        kept = _scans.get(key)
        if kept is not None and kept[1] == changed and now - kept[0] < SCAN_KEPT_S:
            return copy.deepcopy(kept[2])
    found = scan_now(root)
    with _scans_lock:
        if len(_scans) >= SCANS_KEPT:
            _scans.pop(min(_scans, key=lambda name: _scans[name][0]))
        _scans[key] = (now, changed, copy.deepcopy(found))
    return found


def scan_now(root: Path) -> dict[str, Any]:
    """What a repository holds and where: playbook folders, role folders, collection folders,
    inventory files, what its ansible.cfg says; the mapping that would use it as it is; and the
    moves that would put it in Antsible's layout."""
    playbooks: dict[str, list[str]] = {}
    beside: dict[str, set[str]] = {}
    roles, collections, inventories = [], [], []
    for here, folders, files in _walk(root):
        relative = here.relative_to(root).as_posix()
        relative = "" if relative == "." else relative
        beside[relative] = set(folders)
        for name in files:
            path = here / name
            if path.suffix in YAML and name not in INVENTORY_NAMES and path.is_file() \
                    and not path.is_symlink() and path.stat().st_size <= MAX_PLAYBOOK \
                    and "roles" not in Path(relative).parts and "group_vars" not in relative \
                    and "host_vars" not in relative:
                if plays_of(path.read_text(encoding="utf-8", errors="replace")) is not None:
                    playbooks.setdefault(relative, []).append(name)
            # Named like an inventory, or an INI file (ansible.cfg aside), as inventories often are.
            if (name in INVENTORY_NAMES or (name.endswith(".ini") and name != "ansible.cfg")) \
                    and not path.is_symlink():
                inventories.append(f"{relative}/{name}".lstrip("/"))
        if here.name == "roles" and any(_is_role(here / name) for name in folders):
            roles.append(relative)
        # Collections folders are not walked into; one is known by what it holds.
        holder = here / "collections"
        holds = (holder / "requirements.yml").is_file() or (holder / "ansible_collections").is_dir()
        if holder.is_dir() and not holder.is_symlink() and holds:
            collections.append(f"{relative}/collections".lstrip("/"))
    cfg = _cfg(root)
    lists = {"roles": roles, "collections": collections, "inventories": inventories}
    for name, existing in lists.items():
        for item in cfg.get(name, []):
            if (root / item).exists() and within(root, root / item) and item not in existing:
                existing.append(item)
    found_playbooks = sorted(playbooks)
    mapping = {
        "playbooks": [folder for folder in found_playbooks if folder not in TOP_PLAYBOOKS],
        "roles": [folder for folder in sorted(set(roles)) if folder != "roles"],
        "collections": [folder for folder in sorted(set(collections)) if folder != "collections"],
    }
    mapping = {name: items for name, items in mapping.items() if items}
    return {
        "playbooks": [{"folder": folder, "files": files}
                      for folder, files in sorted(playbooks.items())],
        "roles": sorted(set(roles)), "collections": sorted(set(collections)),
        "inventories": sorted(set(inventories)), "ansible_cfg": cfg,
        "fits": not mapping, "layout": mapping,
        "moves": moves(playbooks, roles, collections, beside),
    }


def moves(playbooks: dict[str, list[str]], roles: list[str], collections: list[str],
          beside: dict[str, set[str]] | None = None) -> list[dict[str, str]]:
    """The moves that put a repository in Antsible's layout: playbooks into playbooks/, the
    roles folder to roles/, the collections folder to collections/. Only when there is one of
    each, so nothing is merged by guesswork. ``beside`` names the folders next to each playbook
    folder."""
    beside = beside or {}
    found = []
    moved = [folder for folder in sorted(playbooks) if folder not in TOP_PLAYBOOKS]
    for folder in moved:
        found += [{"from": f"{folder}/{name}", "to": f"playbooks/{name}"}
                  for name in playbooks[folder]]
    # Ansible reads group_vars/ and host_vars/ beside a playbook, so they go with the playbooks
    # (from one folder only: two would have to be merged).
    if len(moved) == 1:
        found += [{"from": f"{moved[0]}/{name}", "to": f"playbooks/{name}"}
                  for name in ("group_vars", "host_vars") if name in beside.get(moved[0], ())]
    other_roles = sorted(set(roles) - {"roles"})
    if len(other_roles) == 1 and "roles" not in roles:
        found.append({"from": other_roles[0], "to": "roles"})
    other_collections = sorted(set(collections) - {"collections"})
    if len(other_collections) == 1 and "collections" not in collections:
        found.append({"from": other_collections[0], "to": "collections"})
    # Two playbooks of the same name from different folders would collide: leave them be.
    names = [item["to"] for item in found]
    return [item for item in found if names.count(item["to"]) == 1]


def adapt_commands(found: list[dict[str, str]], branch: str) -> str:
    """The Git commands that make the moves on a new branch, to run in a clone and push for
    review. Playbooks that moved may need their relative paths (vars_files, includes) checked."""
    lines = [f"git switch -c {branch}"]
    parents = sorted({str(Path(item["to"]).parent) for item in found} - {"."})
    lines += [f"mkdir -p -- {shlex.quote(parent)}" for parent in parents]
    for item in found:
        # -- so a path that starts with a dash is a path, never an option.
        lines.append(f"git mv -- {shlex.quote(item['from'])} {shlex.quote(item['to'])}")
    lines += ['git commit -m "Move into the layout Antsible reads"', f"git push -u origin {branch}"]
    return "\n".join(lines) + "\n"


__all__ = ["adapt_commands", "moves", "scan", "scan_now"]
