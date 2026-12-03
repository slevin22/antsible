"""The gathered facts a host page shows: a short allowlist, so that facts that can hold secrets
(the environment, command lines, mounts' options, keys) are never kept."""

# =============================================================================
# Imports
# =============================================================================

from typing import Any


# =============================================================================
# Constants
# =============================================================================

FACTS_FILE = "facts.json"

# Facts kept as they are, by their name without ``ansible_``.
PLAIN = ("distribution", "distribution_version", "distribution_release", "os_family", "system",
         "kernel", "architecture", "hostname", "fqdn", "nodename", "product_name",
         "system_vendor", "virtualization_type", "virtualization_role", "memtotal_mb",
         "processor_count", "processor_cores", "processor_vcpus", "python_version",
         "uptime_seconds", "pkg_mgr", "service_mgr", "all_ipv4_addresses", "all_ipv6_addresses")

# Facts that are mappings, and the parts of them kept.
PARTS = {"default_ipv4": ("address", "interface", "gateway"),
         "default_ipv6": ("address", "interface", "gateway")}

# The modules whose results carry gathered facts.
GATHERING = frozenset({"setup", "gather_facts", "ansible.builtin.setup",
                       "ansible.builtin.gather_facts", "ansible.legacy.setup",
                       "ansible.legacy.gather_facts"})

MAX_LIST = 32


# =============================================================================
# Core logic
# =============================================================================

def safe_facts(raw: Any) -> dict[str, Any]:
    """The allowed part of a result's ``ansible_facts``; anything of an unexpected shape is
    left out."""
    if not isinstance(raw, dict):
        return {}
    facts = {name.removeprefix("ansible_"): value for name, value in raw.items()
             if isinstance(name, str)}
    kept: dict[str, Any] = {}
    for name in PLAIN:
        value = facts.get(name)
        if isinstance(value, (str, int, float)) and not isinstance(value, bool):
            kept[name] = value
        elif isinstance(value, list):
            kept[name] = [item for item in value[:MAX_LIST] if isinstance(item, str)]
    for name, parts in PARTS.items():
        value = facts.get(name)
        if isinstance(value, dict):
            part = {key: value[key] for key in parts if isinstance(value.get(key), str)}
            if part:
                kept[name] = part
    return kept


__all__ = ["FACTS_FILE", "GATHERING", "safe_facts"]
