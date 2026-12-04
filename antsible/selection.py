"""Which hosts a launch would run on, worked out in the server from an inventory's saved
listing and Ansible's host-pattern language, without starting Ansible.

Ordinary patterns are handled: names, ``all`` and ``*``, shell wildcards, ``,`` and ``:``,
``&`` and ``!``. Anything else (a range like ``web[01:03]``, ``~regex``, a variable in a pattern,
``@file``, a host name holding ``:``) raises ``Fallback``, and the caller asks Ansible itself.
Hosts and groups come in Ansible's own order: hosts as first met, a group's children before its
own hosts.
"""

# =============================================================================
# Imports
# =============================================================================

import fnmatch
import re

from pathlib import Path
from typing  import Any

import yaml


# =============================================================================
# Constants
# =============================================================================

MAX_FILE_BYTES = 32 * 1024 * 1024
# A term this tool does not evaluate: Ansible's ranges, regular expressions, files, templates.
UNSUPPORTED    = re.compile(r"[\[\]~@{}]|^-")
LISTING_FILE   = "hosts.yml"


# =============================================================================
# Types
# =============================================================================

class Fallback(Exception):
    """This cannot be worked out here; Ansible has to say."""


class Inventory:
    """Hosts in first-met order, and each group's hosts and children."""

    def __init__(self) -> None:
        self.hosts   : dict[str, None] = {}
        self.members : dict[str, dict[str, None]] = {"all": {}}
        self.children: dict[str, dict[str, None]] = {"all": {}}

    def group(self, name: str) -> None:
        self.members.setdefault(name, {})
        self.children.setdefault(name, {})

    def host(self, name: str) -> None:
        if ":" in name:
            raise Fallback
        self.hosts.setdefault(name)

    def of_group(self, name: str, seen: frozenset[str] = frozenset()) -> dict[str, None]:
        """A group's hosts as Ansible lists them: its children's, then its own."""
        found: dict[str, None] = {}
        if name == "all":
            return dict.fromkeys(self.hosts)
        if name in seen:
            return found
        for child in self.children.get(name, {}):
            found.update(self.of_group(child, seen | {name}))
        found.update(self.members.get(name, {}))
        return found


# =============================================================================
# Helpers
# =============================================================================

def _add_listing(found: Inventory, listing: Any) -> None:
    """Add a saved listing (the YAML inventory saved_as_yaml writes) to ``found``."""
    if not isinstance(listing, dict):
        raise Fallback
    for name, entry in listing.items():
        if not isinstance(name, str) or not isinstance(entry, (dict, type(None))):
            raise Fallback
        entry = entry or {}
        found.group(name)
        for host in entry.get("hosts") or {}:
            found.host(str(host))
            found.members[name][str(host)] = None
        for child in entry.get("children") or {}:
            found.group(str(child))
            found.children[name][str(child)] = None


def inventory_from_listings(paths: list[str]) -> Inventory:
    """The inventory the saved listings at ``paths`` make, as Ansible merges them. Only the
    folders Antsible wrote (each holding a listing) are read; anything else falls back."""
    found = Inventory()
    for path in paths:
        listing = Path(path) / LISTING_FILE
        try:
            if listing.stat().st_size > MAX_FILE_BYTES:
                raise Fallback
            text = listing.read_text(encoding="utf-8")
            data = yaml.load(text, Loader=_Loader)  # noqa: S506 - tags read as text only
        except (OSError, yaml.YAMLError) as error:
            raise Fallback from error
        _add_listing(found, data)
    if not found.hosts:
        raise Fallback
    return found


class _Loader(yaml.SafeLoader):
    """Reads Ansible's tags (!unsafe, !vault) as plain text; nothing is constructed."""


_Loader.add_multi_constructor("!", lambda loader, _tag, node: loader.construct_scalar(node)
                              if isinstance(node, yaml.ScalarNode) else None)


def _terms(pattern: Any) -> list[str]:
    """A ``hosts`` value as its terms, in order."""
    if isinstance(pattern, list):
        pieces = [str(item) for item in pattern if isinstance(item, str)]
        if len(pieces) != len(pattern):
            raise Fallback
    elif isinstance(pattern, str):
        pieces = [pattern]
    else:
        raise Fallback
    terms = [term.strip() for piece in pieces for term in re.split(r"[,:]", piece)]
    if not terms or any(not term or UNSUPPORTED.search(term.lstrip("!&")) for term in terms):
        raise Fallback
    return terms


def _matching(found: Inventory, term: str) -> dict[str, None]:
    """The hosts a plain term names: the groups it matches, then the hosts it matches."""
    matches: dict[str, None] = {}
    for group in [*found.members, *found.children]:
        if fnmatch.fnmatchcase(group, term):
            matches.update(found.of_group(group))
    for host in found.hosts:
        if fnmatch.fnmatchcase(host, term):
            matches[host] = None
    return matches


def hosts_for(found: Inventory, pattern: Any) -> dict[str, None]:
    """The hosts a pattern selects: plain terms joined, then ``&`` terms intersected and ``!``
    terms taken away, in the order Ansible gives."""
    terms = _terms(pattern)
    chosen: dict[str, None] = {}
    plain = [term for term in terms if term[0] not in "!&"]
    for term in plain:
        chosen.update(_matching(found, term))
    if not plain:
        chosen = dict.fromkeys(found.hosts)
    for term in terms:
        if term[0] == "&":
            keep = _matching(found, term[1:])
            chosen = {host: None for host in chosen if host in keep}
        elif term[0] == "!":
            drop = _matching(found, term[1:])
            chosen = {host: None for host in chosen if host not in drop}
    return chosen


def select(found: Inventory, patterns: list[Any], limit: str = "") -> list[str]:
    """The hosts each play's pattern selects (and the limit, when there is one), joined across
    the plays in first-seen order. Falls back when nothing is selected (Ansible then speaks of
    an implicit localhost or of nothing matching) or a pattern is not plain."""
    allowed = hosts_for(found, limit) if limit else None
    chosen: dict[str, None] = {}
    for pattern in patterns:
        for host in hosts_for(found, pattern):
            if allowed is None or host in allowed:
                chosen[host] = None
    if not chosen:
        raise Fallback
    return list(chosen)


__all__ = ["Fallback", "Inventory", "hosts_for", "inventory_from_listings", "select"]
