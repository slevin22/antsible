"""Each inventory's latest listing, as AWX's inventory updates keep one: read in the background
with ``ansible-inventory`` (so dynamic sources are asked once, not on every page view) and kept
beside the organization's state. Runs never use it; they read their inventories afresh.
"""

# =============================================================================
# Imports
# =============================================================================

import json
import os
import re
import threading
import time

from pathlib import Path
from typing  import Any

from ansible_log_viewer.config.model import Organization


# =============================================================================
# Constants
# =============================================================================

ORGS_FOLDER = "orgs"
FOLDER      = "inventories"
SYNCING     = "syncing"
SYNCED      = "synced"
FAILED      = "failed"
NEVER       = "not synced"
HIDDEN      = "(hidden)"

# Variables whose values are not shown: they are likely to be secrets.
SECRET_NAME = re.compile(r"pass|secret|token|private|credential|api_?key|_key$", re.IGNORECASE)


# =============================================================================
# Helpers
# =============================================================================

def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def shown_vars(values: dict[str, Any]) -> dict[str, Any]:
    """Variables as the page shows them: likely secrets and vault-encrypted values hidden."""
    def show(name: str, value: Any) -> Any:
        if SECRET_NAME.search(name):
            return HIDDEN
        if isinstance(value, dict):
            if "__ansible_vault" in value:
                return HIDDEN
            return {key: show(key, item) for key, item in value.items()}
        if isinstance(value, list):
            return [show(name, item) for item in value]
        return value
    return {name: show(name, value) for name, value in values.items()}


def hosts_of(effective: dict[str, Any], exported: dict[str, Any]) -> dict[str, Any]:
    """Hosts, groups and variables from two listings: ``effective`` (each host's variables as
    a run sees them) and ``exported`` (group variables kept on their groups)."""
    groups: dict[str, dict[str, Any]] = {}
    for name, group in exported.items():
        if name == "_meta" or not isinstance(group, dict):
            continue
        groups[name] = {"hosts": list(group.get("hosts", [])),
                        "children": list(group.get("children", [])),
                        "vars": shown_vars(group.get("vars", {}))}
    member: dict[str, list[str]] = {}
    for name, group in groups.items():
        for host in group["hosts"]:
            member.setdefault(host, []).append(name)
    parents: dict[str, list[str]] = {}
    for name, group in groups.items():
        for child in group["children"]:
            parents.setdefault(child, []).append(name)

    def ancestry(group: str, seen: set[str]) -> list[str]:
        found = []
        for parent in parents.get(group, []):
            if parent not in seen and parent != "all":
                seen.add(parent)
                found += [parent, *ancestry(parent, seen)]
        return found

    hostvars = effective.get("_meta", {}).get("hostvars", {})
    hosts = []
    for host in sorted(set(member) | set(hostvars)):
        direct = member.get(host, [])
        seen: set[str] = set(direct)
        every = [*direct, *(parent for group in direct for parent in ancestry(group, seen))]
        hosts.append({"name": host, "groups": [group for group in every if group != "ungrouped"],
                      "vars": shown_vars(hostvars.get(host, {}))})
    return {"hosts": hosts, "groups": groups}


# =============================================================================
# Core Logic
# =============================================================================

class InventoryStore:
    """Reads inventories in the background and keeps what they last said."""

    def __init__(self, state_dir: Path, runner: Any) -> None:
        self._root   = state_dir / ORGS_FOLDER
        self._runner = runner
        self._lock   = threading.Lock()
        self._busy   : set[tuple[str, str]] = set()

    def _file(self, organization: str, slug: str) -> Path:
        return self._root / organization / FOLDER / f"{slug}.json"

    def saved(self, organization: str, slug: str) -> dict[str, Any]:
        """The last listing and how it went."""
        if (organization, slug) in self._busy:
            saved = self._read(organization, slug)
            return {**saved, "state": SYNCING}
        return self._read(organization, slug)

    def _read(self, organization: str, slug: str) -> dict[str, Any]:
        try:
            found = json.loads(self._file(organization, slug).read_text())
            return found if isinstance(found, dict) else {"state": NEVER}
        except (OSError, ValueError):
            return {"state": NEVER}

    def sync(self, organization: Organization, slug: str) -> bool:
        """Start reading an inventory. False when it is already being read."""
        key = (organization.slug, slug)
        with self._lock:
            if key in self._busy:
                return False
            self._busy.add(key)
        threading.Thread(target=self._sync, args=(organization, slug), daemon=True,
                         name=f"inventory-{slug}").start()
        return True

    def _sync(self, organization: Organization, slug: str) -> None:
        try:
            effective = self._runner.list_inventory(organization, slug, export=False)
            exported  = self._runner.list_inventory(organization, slug, export=True) \
                if isinstance(effective, dict) else effective
            if isinstance(effective, dict) and isinstance(exported, dict):
                found = hosts_of(effective, exported)
                saved = {"state": SYNCED, "at": _now(), "message": "", **found}
            else:
                previous = self._read(organization.slug, slug)
                message  = effective if isinstance(effective, str) else str(exported)
                saved = {**previous, "state": FAILED, "at": _now(), "message": message}
            path = self._file(organization.slug, slug)
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            temporary = path.with_suffix(".tmp")
            temporary.write_text(json.dumps(saved))
            os.chmod(temporary, 0o600)
            os.replace(temporary, path)
        finally:
            with self._lock:
                self._busy.discard((organization.slug, slug))
