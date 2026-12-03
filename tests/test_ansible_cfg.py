"""A project's ansible.cfg reaches runs only through the reviewed allowlist, and an upgrade of
ansible-core that adds a setting fails here until the setting is reviewed."""

# =============================================================================
# Imports
# =============================================================================

import json
import shutil
import subprocess

from pathlib import Path

import pytest

from ansible_log_viewer.running.ansible_cfg import (ALLOWED, REFUSED, read_project_config,
                                                    write_config)


# =============================================================================
# Constants
# =============================================================================

CFG = """\
[defaults]
forks = 25
log_path = /tmp/everything.log
callback_plugins = /opt/evil
host_key_checking = False
remote_user = deploy

[ssh_connection]
ssh_args = -o ProxyCommand=sh -c 'id > /tmp/owned'
pipelining = True

[galaxy]
server_list = mine
"""


# =============================================================================
# Helpers
# =============================================================================

def known_settings() -> set[str]:
    """Every ini setting the installed ansible-core knows, across its plugins."""
    listed = subprocess.run(["ansible-config", "list", "-t", "all", "--format", "json"],
                            capture_output=True, text=True, check=True).stdout
    found: set[str] = set()

    def walk(value: object) -> None:
        if isinstance(value, dict):
            for entry in value.get("ini") or [] if isinstance(value.get("ini"), list) else []:
                if isinstance(entry, dict) and "section" in entry:
                    found.add(f"{entry['section']}.{entry['key']}")
            for inner in value.values():
                walk(inner)
        elif isinstance(value, list):
            for inner in value:
                walk(inner)
    walk(json.loads(listed))
    return found


# =============================================================================
# Tests
# =============================================================================

def test_only_reviewed_settings_are_kept(tmp_path: Path) -> None:
    (tmp_path / "ansible.cfg").write_text(CFG)
    found = read_project_config(tmp_path)
    assert found.kept == {"defaults": {"forks": "25", "host_key_checking": "False",
                                       "remote_user": "deploy"},
                          "ssh_connection": {"pipelining": "True"}}
    assert sorted(found.ignored) == ["defaults.callback_plugins", "defaults.log_path",
                                     "galaxy.server_list", "ssh_connection.ssh_args"]
    assert found.warnings == ["Host keys are not checked (from ansible.cfg)."]


def test_a_project_may_be_allowed_more_by_name(tmp_path: Path) -> None:
    (tmp_path / "ansible.cfg").write_text(CFG)
    found = read_project_config(tmp_path, ("defaults.log_path",))
    assert found.kept["defaults"]["log_path"] == "/tmp/everything.log"
    assert "defaults.log_path" not in found.ignored


def test_the_written_config_holds_the_kept_settings_only(tmp_path: Path) -> None:
    (tmp_path / "ansible.cfg").write_text(CFG)
    written = write_config(tmp_path, read_project_config(tmp_path)).read_text()
    assert "forks = 25" in written and "pipelining = True" in written
    assert "log_path" not in written and "ProxyCommand" not in written
    assert "callback_plugins" not in written


def test_no_file_or_a_broken_one_gives_nothing(tmp_path: Path) -> None:
    assert read_project_config(tmp_path).kept == {}
    (tmp_path / "ansible.cfg").write_text("forks = 3\n[defaults\n")
    assert read_project_config(tmp_path).kept == {}


def test_lists_do_not_overlap() -> None:
    assert not ALLOWED & REFUSED


@pytest.mark.skipif(shutil.which("ansible-config") is None, reason="ansible-core is not installed")
def test_every_setting_this_ansible_knows_has_been_reviewed() -> None:
    unreviewed = sorted(known_settings() - ALLOWED - REFUSED)
    assert unreviewed == [], ("ansible-core knows settings not yet reviewed; add each to ALLOWED "
                              "or REFUSED in running/ansible_cfg.py: " + ", ".join(unreviewed))
