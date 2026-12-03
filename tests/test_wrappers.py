"""The antsible-* commands: Ansible's own commands, given Antsible's callback and plugins, the
person's own settings kept; and the server's runs given the same setup."""

# =============================================================================
# Imports
# =============================================================================

import subprocess
import sys

from pathlib import Path

from ansible_log_viewer.events   import EVENTS_FILE
from ansible_log_viewer.wrappers import antsible_environment, command_environment, tool_for

from test_config import write


# =============================================================================
# Tests
# =============================================================================

def test_each_name_stands_for_its_ansible_command() -> None:
    assert tool_for("/usr/bin/antsible-playbook") == "ansible-playbook"
    assert tool_for("ant-playbook") == "ansible-playbook"
    assert tool_for("antsible") == "ansible"
    assert tool_for("ant") is None and tool_for("ansible-playbook") is None


def test_the_persons_own_plugins_and_callbacks_are_kept() -> None:
    env = command_environment("ansible-playbook", {"ANSIBLE_CALLBACKS_ENABLED": "timer,log_viewer",
                                                   "ANSIBLE_LOOKUP_PLUGINS": "/mine",
                                                   "ANTSIBLE_RUN_DIR": "/runs"})
    assert env["ANSIBLE_CALLBACKS_ENABLED"] == "log_viewer,timer"
    assert env["ANSIBLE_LOOKUP_PLUGINS"].endswith(":/mine")
    assert env["ANSIBLE_LOG_VIEWER_DIR"] == "/runs"
    # A command that runs nothing gets plugins but no recording.
    assert "ANSIBLE_LOG_VIEWER_DIR" not in antsible_environment("ansible-doc", "/runs")


def test_ant_playbook_records_its_run(tmp_path: Path) -> None:
    write(tmp_path, "site.yml", "- hosts: all\n  gather_facts: false\n  tasks:\n"
                                "    - ansible.builtin.debug: { msg: hello from antsible }\n")
    write(tmp_path, "inventory.ini",
          f"web1 ansible_connection=local ansible_python_interpreter={sys.executable}\n")
    runs = tmp_path / "runs"
    done = subprocess.run(
        [sys.executable, "-c", "import sys; sys.argv[0] = 'ant-playbook'; "
                               "from ansible_log_viewer.wrappers import main; main()",
         "-i", "inventory.ini", "site.yml"],
        cwd=tmp_path, capture_output=True, text=True, timeout=120, check=False,
        env={**command_environment("ansible-playbook", {"PATH": "/usr/local/bin:/usr/bin:/bin",
                                                        "HOME": str(tmp_path)}),
             "ANTSIBLE_RUN_DIR": str(runs), "ANSIBLE_LOG_VIEWER_DIR": str(runs)})
    assert done.returncode == 0, done.stderr[-2000:]
    (run,) = runs.iterdir()
    assert "hello from antsible" in (run / EVENTS_FILE).read_text()
