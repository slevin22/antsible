"""The antsible-* commands: Ansible's own commands, given Antsible's callback and plugins, the
person's own settings kept; and the server's runs given the same setup."""

# =============================================================================
# Imports
# =============================================================================

import os
import subprocess
import sys

from pathlib import Path

import pytest

from antsible.events   import EVENTS_FILE
from antsible.wrappers import (DEFAULT_RUNS, antsible_environment, command_environment,
                               default_runs, tool_for)

from test_config import write


# =============================================================================
# Tests
# =============================================================================

def test_each_name_stands_for_its_ansible_command() -> None:
    assert tool_for("/usr/bin/antsible-playbook") == "ansible-playbook"
    assert tool_for("ants-playbook") == "ansible-playbook"
    assert tool_for("ant-playbook") is None  # Apache Ant's name, never ours
    assert tool_for("antsible") == "ansible"
    assert tool_for("ant") is None and tool_for("ansible-playbook") is None


def test_the_persons_own_plugins_and_callbacks_are_kept() -> None:
    env = command_environment("ansible-playbook", {"ANSIBLE_CALLBACKS_ENABLED": "timer,antsible",
                                                   "ANSIBLE_LOOKUP_PLUGINS": "/mine",
                                                   "ANTSIBLE_RUN_DIR": "/runs"})
    assert env["ANSIBLE_CALLBACKS_ENABLED"] == "antsible,timer"
    assert env["ANSIBLE_LOOKUP_PLUGINS"].endswith(":/mine")
    assert env["ANTSIBLE_RUN_DIR"] == "/runs"
    # A command that runs nothing gets plugins but no recording.
    assert "ANTSIBLE_RUN_DIR" not in antsible_environment("ansible-doc", "/runs")


def test_ant_playbook_records_its_run(tmp_path: Path) -> None:
    write(tmp_path, "site.yml", "- hosts: all\n  gather_facts: false\n  tasks:\n"
                                "    - ansible.builtin.debug: { msg: hello from antsible }\n")
    write(tmp_path, "inventory.ini",
          f"web1 ansible_connection=local ansible_python_interpreter={sys.executable}\n")
    runs = tmp_path / "runs"
    done = subprocess.run(
        [sys.executable, "-c", "import sys; sys.argv[0] = 'ants-playbook'; "
                               "from antsible.wrappers import main; main()",
         "-i", "inventory.ini", "site.yml"],
        cwd=tmp_path, capture_output=True, text=True, timeout=120, check=False,
        env={**command_environment("ansible-playbook", {"PATH": "/usr/local/bin:/usr/bin:/bin",
                                                        "HOME": str(tmp_path)}),
             "ANTSIBLE_RUN_DIR": str(runs)})
    assert done.returncode == 0, done.stderr[-2000:]
    (run,) = runs.iterdir()
    events = (run / EVENTS_FILE).read_text()
    assert "hello from antsible" in events
    # A run started from a shell says who started it, for the Runs page.
    assert '"launched_by":"shell:' in events


def test_runs_go_to_the_servers_shared_folder_only_when_it_may_be_written(tmp_path: Path) -> None:
    shared = tmp_path / "antsible-runs"
    assert default_runs(str(shared)) == DEFAULT_RUNS
    shared.mkdir()
    assert default_runs(str(shared)) == str(shared)
    if os.geteuid() == 0:
        return  # root may write anywhere
    shared.chmod(0o500)
    try:
        assert default_runs(str(shared)) == DEFAULT_RUNS
    finally:
        shared.chmod(0o700)


def test_antsible_inventories_are_found_in_every_form_of_inventory_argument() -> None:
    from antsible.wrappers import inventory_arguments
    given = ["site.yml", "-i", "antsible:lab", "--inventory=antsible:web/prod", "-iantsible:x",
             "--inventory", "hosts.ini", "-i", "plain.yml"]
    assert inventory_arguments(given) == [(2, "lab"), (3, "web/prod"), (4, "x")]


def test_an_antsible_inventory_becomes_its_sources_paths(tmp_path: Path) -> None:
    from antsible.wrappers import NotAnInventory, resolve_inventories
    root = tmp_path / "etc" / "antsible.d"
    write(root, "orgs/web/org.yml", "name: Web\n")
    write(root, "orgs/web/inventories/lab/inventory.yml", "name: Lab\n")
    write(root, "orgs/web/inventories/lab/hosts/hosts.yml", "all:\n  hosts:\n    web1:\n")
    environ = {"ANTSIBLE_CONFIG_DIR": str(tmp_path / "etc"),
               "ANTSIBLE_STATE_DIR": str(tmp_path / "state")}
    arguments, owner = resolve_inventories(["-i", "antsible:lab", "site.yml"], environ,
                                           tmp_path / "private")
    assert owner == "web"
    assert arguments == ["-i", str((root / "orgs/web/inventories/lab/hosts").resolve()),
                         "site.yml"]
    untouched = ["-i", "hosts.ini", "site.yml"]
    assert resolve_inventories(untouched, environ, tmp_path / "private") == (untouched, "")
    with pytest.raises(NotAnInventory, match="no inventory “gone”"):
        resolve_inventories(["-i", "antsible:web/gone"], environ, tmp_path / "private")
