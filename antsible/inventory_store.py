"""Each inventory's latest listing, as AWX's inventory updates keep one: each source read in the
background with ``ansible-inventory`` (so dynamic sources are asked once, not on every page view),
by itself or with the others, and kept beside the organization's state with how its last read
went. The inventory's hosts are its sources' listings merged as Ansible merges several
--inventory.

What runs use is each source's saved listing of what the source itself says (Ansible's vars
plugins off); the ``group_vars/`` and ``host_vars/`` beside the source are read beside it at
run time (see inventories.stand_in), so every variable keeps Ansible's precedence. The page's
variables are Ansible's own answer over those saved copies, never worked out here.
"""

# =============================================================================
# Imports
# =============================================================================

import hashlib
import json
import logging
import os
import re
import threading
import time

from pathlib import Path
from typing  import Any

from antsible.config.model    import Inventory, InventorySource, Organization
from antsible.inventories    import (InventoryFailed, credentials_for, definition_of, hosts_in,
                                     made_from)
from antsible.inventory_runs import ReadRun, found_note


# =============================================================================
# Constants
# =============================================================================

LOGGER      = logging.getLogger(__name__)
ORGS_FOLDER = "orgs"
FOLDER      = "inventories"
SYNCING     = "syncing"
SYNCED      = "synced"
FAILED      = "failed"
NEVER       = "not synced"
HIDDEN      = "(hidden)"
# A group's setting that orders it among groups of its depth; not a variable of its hosts.
GROUP_PRIORITY = "ansible_group_priority"
# Each source's whole listing as last read, for runs: in the state folder, the service's own.
SAVED_FOLDER = "saved"
# How long a run waits for a read of its inventory that someone else started.
READ_WAIT_S = 180

# Variables whose values are not shown: they are likely to be secrets.
SECRET_NAME = re.compile(r"pass|secret|token|private|credential|api_?key|_key$", re.IGNORECASE)


# =============================================================================
# Helpers
# =============================================================================

def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def shown_vars(values: dict[str, Any]) -> dict[str, Any]:
    """Variables as the page shows them: likely secrets and vault-encrypted values hidden, and
    a value Ansible marked unsafe (never templated: a rule's result, say) shown as itself."""
    def show(name: str, value: Any) -> Any:
        if SECRET_NAME.search(name):
            return HIDDEN
        if isinstance(value, dict):
            if "__ansible_vault" in value:
                return HIDDEN
            if set(value) == {"__ansible_unsafe"}:
                return show(name, value["__ansible_unsafe"])
            return {key: show(key, item) for key, item in value.items()}
        if isinstance(value, list):
            return [show(name, item) for item in value]
        return value
    return {name: show(name, value) for name, value in values.items()}


def listing_of(effective: dict[str, Any], exported: dict[str, Any]) -> dict[str, Any]:
    """One source's listing as kept, from ``effective`` (each host's variables as a run sees
    them) and ``exported`` (group variables kept on their groups, each host's own variables),
    with likely secrets hidden."""
    groups: dict[str, dict[str, Any]] = {}
    for name, group in exported.items():
        if name == "_meta" or not isinstance(group, dict):
            continue
        groups[name] = {"hosts": list(group.get("hosts", [])),
                        "children": list(group.get("children", [])),
                        "vars": shown_vars(group.get("vars", {}))}
    own = exported.get("_meta", {}).get("hostvars", {})
    return {"groups": groups,
            "host_vars": {host: shown_vars(values) for host, values in own.items()},
            "effective": {host: shown_vars(values) for host, values
                          in effective.get("_meta", {}).get("hostvars", {}).items()}}


def _parents_of(groups: dict[str, dict[str, Any]]) -> dict[str, list[str]]:
    parents: dict[str, list[str]] = {}
    for name, group in groups.items():
        for child in group["children"]:
            parents.setdefault(child, []).append(name)
    return parents


def _ancestry(group: str, parents: dict[str, list[str]], seen: set[str]) -> list[str]:
    found = []
    for parent in parents.get(group, []):
        if parent not in seen:
            seen.add(parent)
            found += [parent, *_ancestry(parent, parents, seen)]
    return found


def _effective(groups: dict[str, dict[str, Any]], host_vars: dict[str, dict[str, Any]],
               ) -> dict[str, dict[str, Any]]:
    """Each host's variables as Ansible works them out from merged sources: ``all`` first, then
    its groups from the shallowest down (by ansible_group_priority, then name, at one depth),
    then the host's own, each later one replacing what came before."""
    parents = _parents_of(groups)
    depths: dict[str, int] = {}

    def depth(group: str, seen: frozenset[str] = frozenset()) -> int:
        if group == "all" or group in seen:
            return 0
        if group not in depths:
            depths[group] = 1 + max((depth(parent, seen | {group})
                                     for parent in parents.get(group, ["all"])), default=0)
        return depths[group]

    def priority(group: str) -> int:
        value = groups.get(group, {}).get("vars", {}).get(GROUP_PRIORITY, 1)
        return value if isinstance(value, int) else 1

    member: dict[str, list[str]] = {}
    for name, group in groups.items():
        for host in group["hosts"]:
            member.setdefault(host, []).append(name)
    found = {}
    for host in set(member) | set(host_vars):
        direct = member.get(host, [])
        every  = {"all", *direct, *(parent for group in direct
                                    for parent in _ancestry(group, parents, set()))}
        values: dict[str, Any] = {}
        for ancestor in sorted(every, key=lambda name: (depth(name), priority(name), name)):
            # The priority orders groups; Ansible never gives it to hosts as a variable.
            values.update({name: value for name, value
                           in groups.get(ancestor, {}).get("vars", {}).items()
                           if name != GROUP_PRIORITY})
        found[host] = {**values, **host_vars.get(host, {})}
    return found


def merged(listings: list[tuple[str, dict[str, Any]]],
           effective: dict[str, Any] | None = None) -> dict[str, Any]:
    """Hosts, groups and variables from sources' listings, merged as Ansible merges several
    --inventory: a host or group in several is one, later sources' variables replacing earlier
    ones'. Each host says which sources it came from. ``effective``, each host's variables as
    Ansible itself gave them for the sources together, is used when given; without it they
    are worked out here, roughly (group_vars/ files rank as the inventory's own)."""
    groups    : dict[str, dict[str, Any]] = {}
    host_vars : dict[str, dict[str, Any]] = {}
    if len(listings) == 1:
        groups, effective = listings[0][1]["groups"], listings[0][1]["effective"]
    else:
        for _, listing in listings:
            for name, group in listing["groups"].items():
                into = groups.setdefault(name, {"hosts": [], "children": [], "vars": {}})
                into["hosts"]    += [host for host in group["hosts"] if host not in into["hosts"]]
                into["children"] += [child for child in group["children"]
                                     if child not in into["children"]]
                into["vars"]      = {**into["vars"], **group["vars"]}
            for host, values in listing["host_vars"].items():
                host_vars[host] = {**host_vars.get(host, {}), **values}
        if effective is None:
            effective = _effective(groups, host_vars)
    origins: dict[str, list[str]] = {}
    for name, listing in listings:
        for host in {*listing["effective"], *(host for group in listing["groups"].values()
                                              for host in group["hosts"])}:
            origins.setdefault(host, []).append(name)
    member: dict[str, list[str]] = {}
    for name, group in groups.items():
        for host in group["hosts"]:
            member.setdefault(host, []).append(name)
    parents = _parents_of(groups)
    hosts = []
    for host in sorted(set(member) | set(effective)):
        direct = member.get(host, [])
        seen: set[str] = set(direct)
        every = [*direct, *(parent for group in direct
                            for parent in _ancestry(group, parents, seen))]
        hosts.append({"name": host,
                      "groups": [group for group in every if group not in ("ungrouped", "all")],
                      "vars": effective.get(host, {}), "sources": origins.get(host, [])})
    return {"hosts": hosts, "groups": groups}


def rules_added(before: dict[str, Any], before_exported: dict[str, Any],
                after: dict[str, Any], after_exported: dict[str, Any],
                ) -> tuple[dict[str, Any], dict[str, Any]]:
    """What a rules source adds, as an ``ansible-inventory --list`` answer (the effective one
    and the exported one, for listing_of), from the sources before it read without it and with
    it: groups it made or put more hosts (or groups) in, with just those, and each host's
    variables it set or changed. merged() then says the rules gave only that."""
    def changed(was: dict[str, Any], now: dict[str, Any]) -> dict[str, Any]:
        old = was.get("_meta", {}).get("hostvars", {})
        found = {}
        for host, values in now.get("_meta", {}).get("hostvars", {}).items():
            differ = {name: value for name, value in values.items()
                      if name not in old.get(host, {}) or old[host][name] != value}
            if differ:
                found[host] = differ
        return found
    groups: dict[str, Any] = {}
    for name, group in after_exported.items():
        if name == "_meta" or not isinstance(group, dict):
            continue
        earlier = before_exported.get(name)
        was = earlier if isinstance(earlier, dict) else {}
        hosts = [host for host in group.get("hosts", []) if host not in was.get("hosts", [])]
        children = [child for child in group.get("children", [])
                    if child not in was.get("children", [])]
        if hosts or children or not isinstance(earlier, dict):
            groups[name] = {"hosts": hosts, "children": children}
    return ({"_meta": {"hostvars": changed(before, after)}},
            {**groups, "_meta": {"hostvars": changed(before_exported, after_exported)}})


def hosts_of(effective: dict[str, Any], exported: dict[str, Any]) -> dict[str, Any]:
    """Hosts, groups and variables of one listing (see listing_of)."""
    found = merged([("", listing_of(effective, exported))])
    for host in found["hosts"]:
        del host["sources"]
    return found


# =============================================================================
# Core Logic
# =============================================================================

class InventoryStore:
    """Reads inventories' sources in the background and keeps what each last said."""

    def __init__(self, state_dir: Path, runner: Any) -> None:
        self._root   = state_dir / ORGS_FOLDER
        self._runner = runner
        self._lock   = threading.Lock()
        # (organization, inventory, source) being read now.
        self._busy   : set[tuple[str, str, str]] = set()
        # The run each read being done now is written as, so its output can be followed.
        self._live   : dict[tuple[str, str, str], str] = {}
        # Each inventory's file as parsed, and its listings merged, kept while the file is
        # unchanged (its stat is the key): pages ask for the same inventory many times.
        self._parsed : dict[tuple[str, str], tuple[Any, dict[str, Any]]] = {}
        self._merges : dict[tuple[str, str], tuple[Any, tuple[Any, ...], Any]] = {}

    def _file(self, organization: str, slug: str) -> Path:
        return self._root / organization / FOLDER / f"{slug}.json"

    def saved(self, organization: str, inventory: Inventory) -> dict[str, Any]:
        """The merged listing of an inventory's sources as each was last read, how the whole
        went (any source being read or failed says so), and each source's own state."""
        key, kept = self._parsed_of(organization, inventory.slug)
        legacy  = "sources" not in kept
        found_sources = kept.get("sources")
        every: dict[str, Any] = found_sources if isinstance(found_sources, dict) else {}
        sources = []
        for source in inventory.sources:
            entry = every.get(source.name)
            entry = dict(entry) if isinstance(entry, dict) else {}
            if legacy and len(inventory.sources) == 1:
                # Kept before sources existed: the whole is the one source.
                entry = {name: kept[name] for name in ("state", "at", "message") if name in kept}
            if (organization, inventory.slug, source.name) in self._busy:
                entry["state"] = SYNCING
                entry["run"]   = self._live.get((organization, inventory.slug, source.name),
                                                entry.get("run", ""))
            entry.setdefault("state", NEVER)
            sources.append({"name": source.name, "kind": source.kind, **entry})
        listings = [(entry["name"], entry["listing"]) for entry in sources
                    if isinstance(entry.get("listing"), dict)]
        together = kept.get("effective") if isinstance(kept.get("effective"), dict) else None
        signature = tuple(name for name, _ in listings)
        cached = self._merges.get((organization, inventory.slug))
        if key is not None and cached is not None and cached[0] == key and cached[1] == signature:
            found, counts = cached[2]
        else:
            found = merged(listings, together) if listings else \
                {"hosts": kept.get("hosts", []), "groups": kept.get("groups", {})} if legacy else \
                {"hosts": [], "groups": {}}
            counts = {name: len(merged([(name, listing)])["hosts"]) for name, listing in listings}
            if key is not None:
                self._merges[(organization, inventory.slug)] = (key, signature, (found, counts))
        for entry in sources:
            listing = entry.pop("listing", None)
            entry["host_count"] = counts[entry["name"]] \
                if listing else len(found["hosts"]) if legacy and len(sources) == 1 else 0
        states  = {entry["state"] for entry in sources}
        failed  = [entry for entry in sources if entry["state"] == FAILED]
        state   = (SYNCING if SYNCING in states else FAILED if failed
                   else NEVER if NEVER in states or not sources else SYNCED)
        times   = [entry["at"] for entry in (failed or sources) if entry.get("at")]
        at      = (max(times) if failed else min(times)) if times else ""
        message = "; ".join(entry.get("message", "") if len(sources) == 1
                            else f"{entry['name']}: {entry.get('message', '')}"
                            for entry in failed)
        if legacy and not listings and kept.get("state") and len(inventory.sources) != 1:
            state, at, message = kept["state"], kept.get("at", ""), kept.get("message", "")
        return {"state": state, "at": at, "message": message, "sources": sources, **found}

    # -- the saved copy runs use ----------------------------------------------

    def saved_file(self, organization: str, slug: str, source: InventorySource) -> Path:
        """Where a source's listing of what it itself says (``ansible-inventory --list
        --export`` with the vars plugins off, Ansible's unsafe and vault markings kept) is
        saved when it is read: named for the source and for what it is, so a source changed
        since (or a new one of the same name) is never given an old listing."""
        name = hashlib.sha256(source.name.encode()).hexdigest()[:20]
        return (self._root / organization / FOLDER / SAVED_FOLDER / slug
                / f"{name}-{definition_of(source)}.json")

    def _keep_saved(self, organization: str, slug: str, source: InventorySource,
                    exported: dict[str, Any]) -> None:
        path = self.saved_file(organization, slug, source)
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(exported))
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
        # What the source used to be (and copies kept before this naming) is never used again.
        name = path.name.split("-", 1)[0]
        for other in path.parent.glob(f"{name}*.json"):
            if other != path:
                other.unlink(missing_ok=True)

    def ready_for_use(self, organization: Organization, names: list[str] | tuple[str, ...],
                      by: str = "a run") -> None:
        """Read first whatever of these inventories (and those they are made from) runs cannot
        use as saved: a source never read, or one older than its inventory's cache timeout.
        Raises InventoryFailed when such a read fails, so a run never uses hosts it was told
        to read again."""
        for slug in made_from(organization, names):
            inventory = organization.inventories.get(slug)
            if inventory is None:
                continue
            # Rules need no saved copy: runs always read their file, after the others.
            due = [source for source in inventory.sources
                   if source.kind not in ("inventory", "rules")
                   and self._due(organization.slug, inventory, source)]
            if not due:
                continue
            self._read_now(organization, slug, [source.name for source in due], by)
            kept = self._read(organization.slug, slug).get("sources")
            kept = kept if isinstance(kept, dict) else {}
            failed = [f"{source.name}: {(kept.get(source.name) or {}).get('message', '')}"
                      for source in due
                      if (kept.get(source.name) or {}).get("state") == FAILED
                      or not self.saved_file(organization.slug, slug, source).is_file()]
            if failed:
                raise InventoryFailed(f"The inventory {inventory.name} could not be read: "
                                      + "; ".join(failed))

    def _due(self, organization: str, inventory: Inventory, source: InventorySource) -> bool:
        path = self.saved_file(organization, inventory.slug, source)
        if not path.is_file():
            return True
        if inventory.cache_minutes is None:
            return False
        return time.time() - path.stat().st_mtime >= inventory.cache_minutes * 60

    def _read_now(self, organization: Organization, slug: str, names: list[str],
                  by: str) -> None:
        """Read these sources now, waiting for any that someone else is reading already."""
        with self._lock:
            mine = [name for name in names if (organization.slug, slug, name) not in self._busy]
            self._busy |= {(organization.slug, slug, name) for name in mine}
        if mine:
            self._sync(organization, slug, mine, by)
        waited = 0.0
        while waited < READ_WAIT_S and any((organization.slug, slug, name) in self._busy
                                           for name in names):
            time.sleep(0.2)
            waited += 0.2

    def _parsed_of(self, organization: str, slug: str) -> tuple[Any, dict[str, Any]]:
        """An inventory's state file, parsed once while it is unchanged, with the key that says
        so. For reading only: what it returns is shared (_read gives a copy to change)."""
        try:
            status = self._file(organization, slug).stat()
            key    = (status.st_mtime_ns, status.st_size, status.st_ino)
        except OSError:
            return None, {}
        held = self._parsed.get((organization, slug))
        if held is not None and held[0] == key:
            return key, held[1]
        kept = self._read(organization, slug)
        self._parsed[(organization, slug)] = (key, kept)
        return key, kept

    def _read(self, organization: str, slug: str) -> dict[str, Any]:
        try:
            found = json.loads(self._file(organization, slug).read_text())
            return found if isinstance(found, dict) else {}
        except (OSError, ValueError):
            return {}

    def sync(self, organization: Organization, slug: str, source: str = "",
             by: str = "") -> bool:
        """Start reading an inventory's sources again, or just the one named, for ``by`` (a
        person, or a schedule), as said in each read's run. False when they are all being read
        already (or there is no such source)."""
        inventory = organization.inventories.get(slug)
        if inventory is None:
            return False
        names = [item.name for item in inventory.sources if not source or item.name == source]
        with self._lock:
            names = [name for name in names if (organization.slug, slug, name) not in self._busy]
            self._busy |= {(organization.slug, slug, name) for name in names}
        if not names:
            return False
        threading.Thread(target=self._sync, args=(organization, slug, names, by), daemon=True,
                         name=f"inventory-{slug}").start()
        return True

    def _start_run(self, organization: Organization, slug: str, name: str,
                   by: str) -> ReadRun | None:
        """The run this read is written as, when the runner keeps runs."""
        run_dir   = getattr(self._runner, "run_dir", None)
        inventory = organization.inventories.get(slug)
        if not isinstance(run_dir, Path) or inventory is None:
            return None
        try:
            run = ReadRun(run_dir, organization.slug, inventory.name, slug, name, by)
        except OSError:
            LOGGER.exception("The read of %s could not be kept as a run", slug)
            return None
        run.learn(self._read_secrets(organization, slug))
        return run

    def _read_secrets(self, organization: Organization, slug: str) -> list[str]:
        """The secret values of the credentials this inventory's read is handed, so its run's
        log hides them. None when the runner cannot say."""
        secret_values = getattr(self._runner, "secret_values", None)
        if not callable(secret_values):
            return []
        try:
            return list(secret_values(organization.slug, credentials_for(organization, [slug])))
        except Exception:  # A secret that cannot be read never stops the read.
            LOGGER.exception("The secrets of the read of %s could not be listed", slug)
            return []

    def _rules_after(self, organization: Organization, slug: str, names: list[str]) -> list[str]:
        """The inventory's rules sources not among ``names`` that a read of ``names`` changes
        the work of (any other source read again), marked as being read; none being read now."""
        inventory = organization.inventories.get(slug)
        if inventory is None or all(item.kind == "rules" for item in inventory.sources
                                    if item.name in names):
            return []
        with self._lock:
            found = [item.name for item in inventory.sources if item.kind == "rules"
                     and item.name not in names
                     and (organization.slug, slug, item.name) not in self._busy]
            self._busy |= {(organization.slug, slug, name) for name in found}
        return found

    def _sync(self, organization: Organization, slug: str, names: list[str], by: str) -> None:
        names = [*names, *self._rules_after(organization, slug, names)]
        try:
            for name in names:
                try:
                    self._sync_source(organization, slug, name, by)
                except Exception:  # One source's trouble never stops the others' reads.
                    LOGGER.exception("The read of %s: %s stopped", slug, name)
                finally:
                    with self._lock:
                        self._busy.discard((organization.slug, slug, name))
                        self._live.pop((organization.slug, slug, name), None)
            self._keep_together(organization, slug)
        finally:
            with self._lock:
                self._busy -= {(organization.slug, slug, name) for name in names}
                for name in names:
                    self._live.pop((organization.slug, slug, name), None)

    def _keep_together(self, organization: Organization, slug: str) -> None:
        """Each host's variables as Ansible gives them for the inventory's saved sources read
        together, for the page, when it has several sources."""
        inventory = organization.inventories.get(slug)
        if inventory is None or len(inventory.sources) < 2:
            return
        try:
            together = self._runner.list_inventory(organization, slug, export=False,
                                                   use_saved=True, saved_only=True)
        except Exception:  # The page then works the variables out itself.
            LOGGER.exception("The sources of %s could not be listed together", slug)
            return
        if not isinstance(together, dict):
            return
        hostvars = together.get("_meta", {}).get("hostvars", {})
        effective = {host: shown_vars(hostvars.get(host, {})) for host in hosts_in(together)}
        self._change(organization.slug, slug, lambda kept: {**kept, "effective": effective})

    def _change(self, organization: str, slug: str, change: Any) -> None:
        """Rewrite an inventory's state as ``change(kept)`` says, one change at a time."""
        with self._lock:
            kept = change(self._read(organization, slug))
            path = self._file(organization, slug)
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            temporary = path.with_suffix(".tmp")
            temporary.write_text(json.dumps(kept))
            os.chmod(temporary, 0o600)
            os.replace(temporary, path)

    def _listed(self, organization: Organization, slug: str, source: InventorySource,
                report: dict[str, Any]) -> tuple[Any, Any, bool]:
        """Read a source: what it itself says (saved for runs), then, from that saved copy, its
        listing with groups' variables and each host's variables as Ansible gives them. Each is
        a listing or why it could not be had; the flag says whether the read gave nothing
        Ansible could parse."""
        name = source.name
        if source.kind == "rules":
            return self._rules_listed(organization, slug, source, report)
        if source.kind == "inventory":
            # Other inventories' hosts, as runs get them: from their saved copies.
            exported = self._runner.list_inventory(organization, slug, export=True,
                                                   source=name, report=report, use_saved=True)
        else:
            own = self._runner.list_inventory(organization, slug, export=True, source=name,
                                              report=report, own_vars=True)
            unparsed = report.get("unparsed") or []
            if isinstance(own, dict) and unparsed and \
                    len(unparsed) >= len(report.get("paths", [])) and not hosts_in(own):
                return own, own, True
            if not isinstance(own, dict):
                return own, own, False
            self._keep_saved(organization.slug, slug, source, own)
            exported = self._runner.list_inventory(organization, slug, export=True,
                                                   source=name, use_saved=True)
        if not isinstance(exported, dict):
            return exported, exported, False
        effective = self._runner.list_inventory(organization, slug, export=False, source=name,
                                                use_saved=True)
        return effective, exported, False

    def _rules_listed(self, organization: Organization, slug: str, source: InventorySource,
                      report: dict[str, Any]) -> tuple[Any, Any, bool]:
        """A rules source's listing: what it adds to the sources before it, as each was last
        read (see rules_added). Nothing of it is saved; runs read its file each time."""
        inventory = organization.inventories[slug]
        index = next(at for at, item in enumerate(inventory.sources) if item.name == source.name)
        earlier = tuple(item.name for item in inventory.sources[:index])
        if not earlier:
            message = f"{source.name} has no sources before it to work on."
            return message, message, False
        found = []
        for names in (earlier, (*earlier, source.name)):
            for export in (True, False):
                # Ansible's own messages are those of the read with the rules.
                said = report if export and len(names) > len(earlier) else None
                listing = self._runner.list_inventory(organization, slug, export=export,
                                                      report=said, use_saved=True,
                                                      saved_only=True, sources=names)
                if not isinstance(listing, dict):
                    return listing, listing, False
                found.append(listing)
        before_exported, before, after_exported, after = found
        effective, exported = rules_added(before, before_exported, after, after_exported)
        return effective, exported, False

    def _sync_source(self, organization: Organization, slug: str, name: str, by: str) -> None:
        inventory = organization.inventories.get(slug)
        source    = next((item for item in inventory.sources if item.name == name), None) \
            if inventory is not None else None
        started   = _now()
        run       = self._start_run(organization, slug, name, by)
        report: dict[str, Any] = {"live": run.note} if run is not None else {}
        if run is not None:
            with self._lock:
                self._live[(organization.slug, slug, name)] = run.run_id
        ended = False
        try:
            try:
                if source is None:
                    raise InventoryFailed(f"There is no source “{name}”.")
                effective, exported, unparsable = self._listed(organization, slug, source,
                                                               report)
            except Exception as error:  # Said in the read's run, and kept as its error.
                LOGGER.exception("The read of %s: %s stopped", slug, name)
                effective = exported = (str(error) if isinstance(error, InventoryFailed)
                                        else f"The read stopped: {type(error).__name__}.")
                unparsable = False
            if unparsable:
                # Ansible succeeds with no hosts when it cannot parse a source at all.
                unparsed = report.get("unparsed") or ["it"]
                reason = report.get("unparsed_reason") or "see the read's output"
                effective = exported = (f"Ansible could not read {unparsed[0]} as an "
                                        f"inventory: {reason}")
            read = isinstance(effective, dict) and isinstance(exported, dict)
            why  = "" if read else effective if isinstance(effective, str) else str(exported)
            listing = listing_of(effective, exported) if read else None
            if run is not None:
                # Read live, the paths and Ansible's messages are in the run already.
                if not report.get("streamed"):
                    for path in report.get("paths", []):
                        run.note(f"Read {path} with ansible-inventory --list.")
                run.note(found_note(listing) if listing is not None
                         else f"Could not be read: {why}")
                if not report.get("streamed"):
                    for line in report.get("said", []):
                        run.note(line)
                run.end(failed=not read)
                ended = True
            known = {item.name for item in inventory.sources} if inventory else set()

            def change(kept: dict[str, Any]) -> dict[str, Any]:
                found = kept.get("sources")
                sources: dict[str, Any] = found if isinstance(found, dict) else {}
                if listing is not None:
                    sources[name] = {"state": SYNCED, "at": _now(), "message": "",
                                     "listing": listing}
                else:
                    before = sources.get(name)
                    sources[name] = {**(before if isinstance(before, dict) else {}),
                                     "state": FAILED, "at": _now(), "message": why}
                sources[name]["run"] = run.run_id if run is not None else ""
                # Sources the config no longer names go; one added while this read went on (so
                # unknown to the config it started with) stays.
                kept["sources"] = {key: value for key, value in sources.items()
                                   if key in known or (isinstance(value, dict)
                                                       and str(value.get("at", "")) >= started)}
                return kept
            self._change(organization.slug, slug, change)
        finally:
            if run is not None and not ended:
                run.end(failed=True)
