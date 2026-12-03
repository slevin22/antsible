"""Only allowlisted facts are kept for a host's page."""

from ansible_log_viewer.host_facts import safe_facts
from ansible_log_viewer.runs       import host_results


def test_only_allowlisted_facts_of_the_right_shape_are_kept() -> None:
    kept = safe_facts({
        "ansible_distribution": "Debian", "ansible_memtotal_mb": 2048,
        "ansible_env": {"AWS_SECRET_ACCESS_KEY": "x"}, "ansible_cmdline": {"root": "/dev/sda"},
        "ansible_default_ipv4": {"address": "10.0.0.5", "macaddress": "aa:bb", "interface": "eth0"},
        "ansible_all_ipv4_addresses": ["10.0.0.5", 7], "ansible_hostname": {"odd": "shape"},
        "ansible_processor_count": True,
    })
    assert kept == {"distribution": "Debian", "memtotal_mb": 2048,
                    "all_ipv4_addresses": ["10.0.0.5"],
                    "default_ipv4": {"address": "10.0.0.5", "interface": "eth0"}}
    assert safe_facts(None) == {} and safe_facts(["x"]) == {}


def test_each_hosts_result_comes_from_the_final_totals() -> None:
    tail = [{"type": "run_end"}, {"type": "stats", "totals": {
        "a": {"ok": 2, "failures": 1}, "b": {"ok": 1, "unreachable": 1},
        "c": {"ok": 3, "changed": 1}, "d": {"ok": 1}, "e": {"skipped": 2}}}]
    assert host_results(tail) == {"a": "failed", "b": "unreachable", "c": "changed",
                                  "d": "ok", "e": "skipped"}
    assert host_results([{"type": "run_start"}]) == {}
