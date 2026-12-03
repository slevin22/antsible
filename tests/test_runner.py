"""The runner, with real ansible-playbook runs on this machine (local connection only)."""

# =============================================================================
# Imports
# =============================================================================

import json
import stat
import time

from pathlib import Path

import pytest

from ansible_log_viewer.config.loader  import load_config
from ansible_log_viewer.config.model   import Organization
from ansible_log_viewer.projects       import ProjectFiles
from ansible_log_viewer.running         import Launch, LaunchRefused, Runner
from ansible_log_viewer.vault.master   import create_key_file, load_master_key
from ansible_log_viewer.vault.store    import Vault

from test_config import write


# =============================================================================
# Constants
# =============================================================================

TOKEN = "canary-token-never-in-argv-or-env"

PLAYBOOK = """\
- name: Use a token
  hosts: all
  gather_facts: false
  tasks:
    - name: Wait if asked
      ansible.builtin.command: sleep {{ pause | default(0) }}
      changed_when: false
    - name: Prove the token arrived without printing it
      ansible.builtin.debug:
        msg: "token length {{ antsible_tokens.api | length }}"
"""

INVENTORY = "localhost ansible_connection=local ansible_python_interpreter=/usr/local/bin/python3\n"


# =============================================================================
# Helpers
# =============================================================================

@pytest.fixture
def setup(tmp_path: Path) -> tuple[Runner, Organization, Path]:
    site = tmp_path / "site"
    write(site, "site.yml", PLAYBOOK)
    write(site, "inventory.ini", INVENTORY)
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", "name: Web\nmembers: [pam:sam]\n")
    write(root, "orgs/web/keys.yml", "keys:\n  api:\n    kind: token\n")
    write(root, "orgs/web/projects/site/project.yml",
          f"name: Site\nrepository: {{ path: {site} }}\n")
    write(root, "orgs/web/projects/site/templates/use-token.yml",
          "name: Use token\nplaybook: site.yml\ninventory: inventory.ini\nkeys: [api]\n"
          "allow_vars: [ansible_port]\n")
    config = load_config(root)
    assert config.problems == []
    organization = config.organizations["web"]

    create_key_file(tmp_path / "master.key")
    vault = Vault(tmp_path / "state", load_master_key(tmp_path / "master.key"))
    vault.of("web").put("api", "token", {"token": TOKEN}, "pam:sam")
    files  = ProjectFiles(tmp_path / "state")
    runner = Runner(tmp_path / "runs", tmp_path / "state", vault, files,
                    lambda _: organization.keys)
    return runner, organization, tmp_path


def launch(organization: Organization, variables: dict[str, object] | None = None) -> Launch:
    project = organization.projects["site"]
    return Launch("web", project, project.templates["use-token"], "pam:sam", "", (), (), False,
                  False, 0, variables or {})


def wait_for(runner: Runner, run_id: str, states: tuple[str, ...], seconds: float = 60) -> str:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        record = runner.record("web", run_id)
        if record is not None and record.state in states:
            return record.state
        time.sleep(0.2)
    raise AssertionError(f"run {run_id} never reached {states}")


# =============================================================================
# Tests
# =============================================================================

def test_a_launched_run_records_itself_and_leaves_nothing_behind(setup) -> None:
    runner, organization, tmp_path = setup
    run_id = runner.launch(launch(organization))
    assert wait_for(runner, run_id, ("finished", "failed")) == "finished"

    events = (tmp_path / "runs" / run_id / "events.jsonl").read_text()
    assert '"organization":"web"' in events and "token length" in events
    assert TOKEN not in events
    output = tmp_path / "state" / "orgs" / "web" / "launches" / f"{run_id}.out"
    assert stat.S_IMODE(output.stat().st_mode) == 0o600
    leftovers = [path.name for path in tmp_path.rglob("*")
                 if path.is_file() and TOKEN.encode() in path.read_bytes()]
    assert leftovers == []


def test_secrets_never_reach_the_command_line_or_environment(setup) -> None:
    runner, organization, _ = setup
    run_id = runner.launch(launch(organization, {"pause": 3}))
    wait_for(runner, run_id, ("running",))
    record = runner.record("web", run_id)
    assert record is not None and record.pid is not None
    time.sleep(0.5)
    process = Path(f"/proc/{record.pid}")
    seen    = (process / "cmdline").read_bytes() + (process / "environ").read_bytes()
    assert TOKEN.encode() not in seen
    assert b"WEBSITE" not in seen
    wait_for(runner, run_id, ("finished", "failed"))


def test_connection_variables_are_refused_unless_allowed(setup) -> None:
    runner, organization, _ = setup
    with pytest.raises(LaunchRefused, match="ansible_connection"):
        runner.launch(launch(organization, {"ansible_connection": "local"}))
    assert runner.launch(launch(organization, {"ansible_port": 22}))


def test_a_cancelled_run_stops(setup) -> None:
    runner, organization, _ = setup
    run_id = runner.launch(launch(organization, {"pause": 60}))
    wait_for(runner, run_id, ("running",))
    time.sleep(1)
    assert runner.cancel("web", run_id, "pam:sam")
    assert wait_for(runner, run_id, ("cancelled",), seconds=30) == "cancelled"
    record = runner.record("web", run_id)
    assert record is not None and record.cancelled_by == "pam:sam"
    assert not runner.cancel("web", run_id, "pam:sam")


def test_launch_records_hold_what_was_asked_not_secrets(setup) -> None:
    runner, organization, tmp_path = setup
    run_id = runner.launch(launch(organization, {"release": "v2"}))
    wait_for(runner, run_id, ("finished", "failed"))
    path  = tmp_path / "state" / "orgs" / "web" / "launches" / f"{run_id}.json"
    saved = json.loads(path.read_text())
    assert saved["asked"]["variables"] == {"release": "v2"}
    assert TOKEN not in json.dumps(saved)


def test_a_run_with_secrets_is_refused_when_they_would_touch_the_disk(
        setup, monkeypatch: pytest.MonkeyPatch) -> None:
    runner, organization, tmp_path = setup
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    from ansible_log_viewer.running import private, runner as runner_module
    monkeypatch.setattr(private, "in_memory", lambda _path: False)
    monkeypatch.setattr(runner_module, "in_memory", lambda _path: False)
    run_id = runner.launch(launch(organization))
    assert wait_for(runner, run_id, ("failed",)) == "failed"
    record = runner.record("web", run_id)
    assert record is not None and "XDG_RUNTIME_DIR" in record.message
    assert not any(TOKEN.encode() in path.read_bytes() for path in tmp_path.rglob("*")
                   if path.is_file())


def test_extra_variables_leave_the_private_folder_once_the_run_has_started(setup) -> None:
    import os
    runner, organization, _ = setup
    run_id = runner.launch(launch(organization, {"pause": 4}))
    wait_for(runner, run_id, ("running",))
    private = Path(os.environ["XDG_RUNTIME_DIR"]) / "antsible" / "web" / run_id
    for _ in range(100):
        if (runner.run_dir / run_id / "events.jsonl").exists() and \
                b"play_start" in (runner.run_dir / run_id / "events.jsonl").read_bytes():
            break
        time.sleep(0.1)
    time.sleep(0.6)
    assert private.is_dir() and not (private / "vars.yml").exists()
    assert wait_for(runner, run_id, ("finished", "failed")) == "finished"


def test_a_run_past_its_time_limit_is_stopped_and_says_so(
        setup, monkeypatch: pytest.MonkeyPatch) -> None:
    from dataclasses import replace

    from ansible_log_viewer.running import runner as runner_module
    runner, organization, _ = setup
    monkeypatch.setattr(runner_module, "MINUTE_S", 1.5)
    project  = organization.projects["site"]
    template = replace(project.templates["use-token"], time_limit=1)
    limited  = replace(launch(organization, {"pause": 30}), template=template)
    run_id   = runner.launch(limited)
    assert wait_for(runner, run_id, ("timed out", "finished", "failed"), seconds=40) == "timed out"
    record = runner.record("web", run_id)
    assert record is not None and "time limit of 1 minute" in record.message
