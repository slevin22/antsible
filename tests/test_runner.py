"""The runner, with real ansible-playbook runs on this machine (local connection only)."""

# =============================================================================
# Imports
# =============================================================================

import json
import stat
import threading
import time

from pathlib import Path

import pytest

from antsible.config.loader import load_config
from antsible.config.model  import Organization
from antsible.projects      import ProjectFiles
from antsible.running       import Launch, LaunchRecord, LaunchRefused, Runner
from antsible.vault.master  import create_key_file, load_master_key
from antsible.vault.store   import Vault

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
    write(root, "orgs/web/credentials.yml", "credentials:\n  api:\n    kind: token\n")
    write(root, "orgs/web/projects/site/project.yml",
          f"name: Site\nrepository: {{ path: {site} }}\n")
    write(root, "orgs/web/projects/site/templates/use-token.yml",
          "name: Use token\nplaybook: site.yml\ninventory: inventory.ini\ncredentials: [api]\n"
          "allow_vars: [ansible_port]\n")
    config = load_config(root)
    assert config.problems == []
    organization = config.organizations["web"]

    create_key_file(tmp_path / "master.key")
    vault = Vault(tmp_path / "state", load_master_key(tmp_path / "master.key"))
    vault.of("web").put("api", "token", {"token": TOKEN}, "pam:sam")
    files  = ProjectFiles(tmp_path / "state")
    runner = Runner(tmp_path / "runs", tmp_path / "state", vault, files,
                    lambda _: organization.credentials)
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
    run_id = runner.launch(launch(organization, {"ansible_port": 22}))
    # Waited for, so it never runs on into later tests.
    assert wait_for(runner, run_id, ("finished", "failed")) in ("finished", "failed")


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
    from antsible.running import private, runner as runner_module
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
    for _ in range(300):
        if (runner.run_dir / run_id / "events.jsonl").exists() and \
                b"play_start" in (runner.run_dir / run_id / "events.jsonl").read_bytes():
            break
        time.sleep(0.1)
    else:
        raise AssertionError("the run's first play never started")
    time.sleep(0.6)
    assert private.is_dir() and not (private / "vars.yml").exists()
    assert wait_for(runner, run_id, ("finished", "failed")) == "finished"


def test_a_run_past_its_time_limit_is_stopped_and_says_so(
        setup, monkeypatch: pytest.MonkeyPatch) -> None:
    from dataclasses import replace

    from antsible.running import runner as runner_module
    runner, organization, _ = setup
    monkeypatch.setattr(runner_module, "MINUTE_S", 1.5)
    project  = organization.projects["site"]
    template = replace(project.templates["use-token"], time_limit=1)
    limited  = replace(launch(organization, {"pause": 30}), template=template)
    run_id   = runner.launch(limited)
    assert wait_for(runner, run_id, ("timed out", "finished", "failed"), seconds=40) == "timed out"
    record = runner.record("web", run_id)
    assert record is not None and "time limit of 1 minute" in record.message


def test_ansible_console_output_is_not_kept(setup) -> None:
    runner, organization, tmp_path = setup
    run_id = runner.launch(launch(organization))
    assert wait_for(runner, run_id, ("finished", "failed")) == "finished"
    output = tmp_path / "state" / "orgs" / "web" / "launches" / f"{run_id}.out"
    assert "token length" not in output.read_text() and "PLAY RECAP" not in output.read_text()


def test_a_run_cancelled_while_it_is_prepared_never_runs_on(setup) -> None:
    runner, organization, _ = setup
    gate     = threading.Event()
    original = runner._prep.collections
    def held(*arguments):  # Preparing takes as long as the test likes.
        gate.wait(30)
        return original(*arguments)
    runner._prep.collections = held
    run_id = runner.launch(launch(organization, {"pause": 60}))
    deadline = time.monotonic() + 10
    while runner.queue.waiting() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert runner.cancel("web", run_id, "pam:sam")
    gate.set()
    assert wait_for(runner, run_id, ("cancelled", "finished", "failed"), seconds=30) == "cancelled"
    record = runner.record("web", run_id)
    assert record is not None and record.cancelled_by == "pam:sam" and record.exit_code != 0


def test_a_run_that_cannot_start_for_any_reason_fails_rather_than_waits(setup, monkeypatch) -> None:
    runner, organization, _ = setup
    def broken(*_arguments):
        raise ValueError("embedded null byte")
    monkeypatch.setattr("antsible.running.runner.command_for", broken)
    run_id = runner.launch(launch(organization))
    assert wait_for(runner, run_id, ("failed", "queued", "running"), seconds=10) in ("failed",
                                                                                     "queued")
    assert wait_for(runner, run_id, ("failed",), seconds=10) == "failed"


def test_runs_a_stopped_server_left_going_are_marked_interrupted(setup) -> None:
    runner, organization, tmp_path = setup
    for state, run_id in (("running", "left-running"), ("queued", "left-queued")):
        runner.records.save(LaunchRecord(run_id, "web", "site", "use-token", "pam:sam", {}, state,
                                         "2026-12-03T10:00:00Z"))
    again = Runner(tmp_path / "runs", tmp_path / "state", runner._prep.vault, runner.files,
                   lambda _: organization.credentials)
    for run_id in ("left-running", "left-queued"):
        record = again.record("web", run_id)
        assert record is not None and record.state == "interrupted"
        assert not again.cancel("web", run_id, "pam:sam")


def test_a_run_counts_a_typed_value_that_holds_a_secret_it_knows(setup) -> None:
    runner, organization, tmp_path = setup
    counted: list[tuple[str, str]] = []
    runner.on_probe = lambda org, person: counted.append((org, person))

    plain = runner.launch(launch(organization, {"note": "an ordinary value"}))
    assert wait_for(runner, plain, ("finished", "failed")) == "finished"
    assert counted == []

    probing = runner.launch(launch(organization, {"note": f"is it {TOKEN}?"}))
    assert wait_for(runner, probing, ("finished", "failed")) == "finished"
    assert counted == [("web", "pam:sam")]
    events = (tmp_path / "runs" / probing / "events.jsonl").read_text()
    assert '"type":"probe"' in events and TOKEN not in events


def test_a_run_sees_the_collections_built_into_its_environment(
        setup: tuple[Runner, Organization, Path]) -> None:
    from antsible.handoff          import Handoff
    from antsible.running.commands import IMAGE_COLLECTIONS, environment_for
    _, organization, tmp_path = setup
    private = tmp_path / "private"
    private.mkdir()
    env = environment_for(launch(organization), "r1", tmp_path / "runs", private,
                          {"main": tmp_path / "site"}, Handoff(), tmp_path / "library")
    # The project's and the library's first, so they win; the environment's own last.
    assert env["ANSIBLE_COLLECTIONS_PATH"].split(":") == [
        str(tmp_path / "site" / "collections"), str(tmp_path / "library"), IMAGE_COLLECTIONS]



def test_a_run_at_the_most_detail_has_ssh_say_how_it_connects(
        setup: tuple[Runner, Organization, Path]) -> None:
    from dataclasses               import replace
    from antsible.handoff          import Handoff
    from antsible.running.commands import environment_for
    _, organization, tmp_path = setup
    private = tmp_path / "private"
    private.mkdir()
    def env(verbosity: int) -> dict[str, str]:
        return environment_for(replace(launch(organization), verbosity=verbosity), "r1",
                               tmp_path / "runs", private, {"main": tmp_path / "site"}, Handoff())
    assert env(4)["ANSIBLE_SSH_VERBOSITY"] == "3"
    assert "ANSIBLE_SSH_VERBOSITY" not in env(3)



def test_ssh_keeps_its_connection_sockets_where_the_path_is_short(
        setup: tuple[Runner, Organization, Path]) -> None:
    from antsible.handoff          import Handoff
    from antsible.running.commands import environment_for
    _, organization, tmp_path = setup
    private = tmp_path / ("a-long-private-folder-" * 4)
    private.mkdir()
    env = environment_for(launch(organization), "20261203-234623-setup-135625-a784c7",
                          tmp_path / "runs", private, {"main": tmp_path / "site"}, Handoff())
    folder = env["ANSIBLE_SSH_CONTROL_PATH_DIR"]
    # Room for Ansible's hash and ssh's temporary suffix within a socket path's limit.
    assert folder.startswith("/tmp/antsible-cp-")
    assert len(folder) + len("/afa7c0ec18.OOiHXwDNKLc7voOw") < 100



def test_a_template_may_have_its_plays_go_through_hosts_freely(
        setup: tuple[Runner, Organization, Path]) -> None:
    from dataclasses               import replace
    from antsible.config.survey    import TEMPLATE_FILE
    from antsible.handoff          import Handoff
    from antsible.running.commands import environment_for
    _, organization, tmp_path = setup
    private = tmp_path / "private"
    private.mkdir()
    plain = launch(organization)
    free  = replace(plain, template=replace(plain.template, strategy="free"))
    def env(chosen: Launch) -> dict[str, str]:
        return environment_for(chosen, "r1", tmp_path / "runs", private,
                               {"main": tmp_path / "site"}, Handoff())
    assert env(free)["ANSIBLE_STRATEGY"] == "free"
    assert "ANSIBLE_STRATEGY" not in env(plain)
    assert not TEMPLATE_FILE.fields["strategy"].check("free", ())
    assert TEMPLATE_FILE.fields["strategy"].check("anything", ())
