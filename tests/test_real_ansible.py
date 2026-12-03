"""End-to-end behavior under whichever ansible-core is installed."""

# =============================================================================
# Imports
# =============================================================================

import json
import re
import stat
import subprocess
import time

from pathlib import Path

import pytest

from conftest import PlaybookRun, prepare, settings

from antsible.events    import EventReader
from antsible.model     import RunModel
from antsible.redaction import MASK


# =============================================================================
# Constants
# =============================================================================

EXPECTED_ORDER = [
    "Wait a little",
    "web : Write configuration",
    "Include more work",
    "Included first",
    "Included second",
    "Loop over things",
    "Fails on one host",
    "Only where the block went well",
    "Recover",
    "Ignored failure",
    "Print everything secret",
    "Secrets demo, open me to see what is masked",
    "Skipped on every host",
    "Skipped on some hosts",
    "Hidden by no_log",
    "Hidden loop by no_log",
    "Read a private key",
    "Retry until it works",
    "Fail for good on one host",
    "Final task",
    "web : Restart service",
]

CANARIES = ["canary-vault-file-value", "canary-vault-inline-value", "canary-no-log-value",
            "canary-environment-token", "canarykeyline0001", "hunter22",
            "Y2FuYXJ5LXZhdWx0LWZpbGUtdmFsdWU", "canary-under-secret-name",
            "canary-bearer-value", "canary-url-value", "canary-flag-value"]


# =============================================================================
# Helpers
# =============================================================================

def headings(log: str) -> list[str]:
    return re.findall(r"^(?:TASK|RUNNING HANDLER) \[(.*)\] \*+$", log, re.M)


def model_of(run: PlaybookRun) -> RunModel:
    model = RunModel()
    for event in run.events:
        model.apply(event)
    return model


# =============================================================================
# Tests
# =============================================================================

def test_plugin_reports_no_problems(playbook_run: PlaybookRun) -> None:
    assert "log_viewer:" not in playbook_run.output
    assert "Callback dispatch" not in playbook_run.output
    assert not [event for event in playbook_run.events if "withheld" in event]


def test_each_task_has_one_heading_in_playbook_order(playbook_run: PlaybookRun) -> None:
    assert headings(playbook_run.log)[:len(EXPECTED_ORDER) - 1] == EXPECTED_ORDER[:-1]
    assert set(headings(playbook_run.log)[len(EXPECTED_ORDER) - 1:]) == {EXPECTED_ORDER[-1]}


def test_hosts_are_in_inventory_order_under_each_heading(playbook_run: PlaybookRun) -> None:
    section = playbook_run.log.split("TASK [Wait a little]")[1].split("\nTASK")[0]
    assert re.findall(r"ok: \[(\w+)\]", section) == ["web1", "web2", "web3", "web4"]


def test_the_run_really_was_interleaved(playbook_run: PlaybookRun) -> None:
    starts = [event["host"] for event in playbook_run.events if event["type"] == "host_start"]
    assert starts != sorted(starts)
    model  = model_of(playbook_run)
    first  = model.plays[0].ordered_tasks()[0]
    second = model.plays[0].ordered_tasks()[1]
    assert second.cells["web4"].started < (first.cells["web1"].ended or 0)


def test_no_secret_reaches_disk(playbook_run: PlaybookRun) -> None:
    for path in playbook_run.run_dir.iterdir():
        text  = path.read_text(encoding="utf-8")
        found = [secret for secret in CANARIES if secret in text]
        assert not found, f"{path.name}: {found}"


def test_the_secrets_demo_masks_values_but_keeps_their_surroundings(
    playbook_run: PlaybookRun,
) -> None:
    task = next(task for task in model_of(playbook_run).tasks()
                if task.name.startswith("Secrets demo"))
    shown = task.cells["web1"].result["msg"]
    assert shown == {
        "ordinary_value"         : "this value stays readable",
        "from_vault_file"        : MASK,
        "from_inline_vault"      : MASK,
        "vault_value_in_base64"  : MASK,
        "known_value_inside_text": f"logging in with {MASK} now",
        "api_key"                : MASK,
        "bearer_header"          : shown["bearer_header"],
        "link"                   : f"https://me:{MASK}@example.test/path",
        "command_line"           : f"tool --password {MASK} --verbose",
    }
    assert shown["bearer_header"].startswith("Authorization: ")


def test_masking_leaves_ordinary_output_alone(playbook_run: PlaybookRun) -> None:
    assert "recovered" in playbook_run.log
    assert "(item=alpha)" in playbook_run.log
    assert "web4 cannot continue" in playbook_run.log


def test_debug_output_and_arguments_are_kept_for_details(playbook_run: PlaybookRun) -> None:
    task = model_of(playbook_run).plays[0].ordered_tasks()[0]
    assert any("EXEC" in line for line in task.cells["web1"].debug)
    assert "invocation" in task.cells["web1"].result


def test_no_log_tasks_record_no_debug_output(playbook_run: PlaybookRun) -> None:
    hidden = [task for task in model_of(playbook_run).tasks() if task.name.startswith("Hidden")]
    assert len(hidden) == 2
    assert not [cell for task in hidden for cell in task.cells.values() if cell.debug]


def test_debug_capture_does_not_make_the_terminal_verbose(playbook_run: PlaybookRun) -> None:
    assert "EXEC" not in playbook_run.output


def test_retries_failures_and_recap_are_in_the_log(playbook_run: PlaybookRun) -> None:
    assert "FAILED - RETRYING: [web1]: Retry until it works (2 retries left)." in playbook_run.log \
        or "FAILED - RETRYING: [web1]: Retry until it works (3 retries left)." in playbook_run.log
    assert "fatal: [web4]: FAILED!" in playbook_run.log
    assert "...ignoring" in playbook_run.log
    assert re.search(r"^web3 +: ok=\d+ .*rescued=1", playbook_run.log, re.M)


def test_recorded_files_are_private(playbook_run: PlaybookRun) -> None:
    for path in [playbook_run.run_dir, *playbook_run.run_dir.iterdir()]:
        assert stat.S_IMODE(path.stat().st_mode) & 0o077 == 0, path


@pytest.mark.parametrize("extra", [["--syntax-check"], ["--list-tasks"]])
def test_commands_that_run_nothing_record_nothing(tmp_path: Path, extra: list[str]) -> None:
    prepare(tmp_path / "work")
    subprocess.run(
        ["ansible-playbook", "-i", "inventory.ini", "site.yml",
         "--vault-password-file", "vault-pass", *extra],
        cwd=tmp_path / "work", env=settings(tmp_path / "runs"), check=True, capture_output=True,
    )
    assert not (tmp_path / "runs").exists()


def test_interrupted_run_still_gets_a_log(tmp_path: Path) -> None:
    prepare(tmp_path / "work")
    process = subprocess.Popen(
        ["ansible-playbook", "-i", "inventory.ini", "site.yml",
         "--vault-password-file", "vault-pass"],
        cwd=tmp_path / "work", env=settings(tmp_path / "runs"),
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
    )
    # Interrupt once web1 has started a task, not after a guess at how long that takes.
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        found = list(tmp_path.glob("runs/*/events.jsonl"))
        if found and '"host":"web1"' in found[0].read_text(encoding="utf-8"):
            break
        time.sleep(0.1)
    else:
        raise AssertionError("web1 never started a task")
    process.send_signal(2)
    process.wait(timeout=30)

    (run_dir,) = (tmp_path / "runs").iterdir()
    log        = (run_dir / "ordered.log").read_text(encoding="utf-8")
    ends       = [event for event in EventReader(run_dir).read_new() if event["type"] == "run_end"]
    assert [event["outcome"] for event in ends] == ["interrupted"]
    assert "run interrupted" in log
    assert "unfinished: [web1]" in log or "ok: [web1]" in log


def test_gathered_facts_are_kept_only_from_the_allowlist(tmp_path: Path) -> None:
    prepare(tmp_path / "work")
    (tmp_path / "work/facts.yml").write_text(
        "- hosts: web1\n  gather_facts: true\n"
        "  environment: { CANARY_TOKEN: canary-env-value, BUILD_LABEL: plain-env-value }\n"
        "  tasks: [ { ansible.builtin.debug: { msg: hi } } ]\n", encoding="utf-8")
    subprocess.run(["ansible-playbook", "-i", "inventory.ini", "facts.yml",
                    "--vault-password-file", "vault-pass"],
                   cwd=tmp_path / "work", env=settings(tmp_path / "runs"), check=True,
                   capture_output=True)
    (run_dir,) = (tmp_path / "runs").iterdir()
    facts = json.loads((run_dir / "facts.json").read_text(encoding="ascii"))
    assert set(facts) == {"web1"}
    assert {"distribution", "hostname", "python_version"} <= set(facts["web1"])
    assert not {"env", "cmdline", "proc_cmdline", "mounts", "ssh_host_key_rsa_public"} \
        & set(facts["web1"])
    assert "canary-env-value" not in (run_dir / "facts.json").read_text(encoding="ascii")
    # Nor in the gathering task's stored result, which anyone who can see the run may open.
    results = [event["result"] for event in EventReader(run_dir).read_new()
               if event["type"] == "host_result" and "ansible_facts" in event.get("result", {})]
    assert results
    for result in results:
        assert set(result["ansible_facts"]) <= set(facts["web1"]) | {"default_ipv6"}
        assert "plain-env-value" not in json.dumps(result)


def test_a_result_registered_under_a_secret_name_is_masked_from_then_on(tmp_path: Path) -> None:
    prepare(tmp_path / "work")
    (tmp_path / "work/made.yml").write_text(
        "- hosts: web1\n  gather_facts: false\n  tasks:\n"
        "    - { ansible.builtin.command: echo made-on-the-fly-77, register: db_password,"
        " changed_when: false }\n"
        "    - { ansible.builtin.debug: { msg: 'it is {{ db_password.stdout }}' } }\n",
        encoding="utf-8")
    subprocess.run(["ansible-playbook", "-i", "inventory.ini", "made.yml",
                    "--vault-password-file", "vault-pass"],
                   cwd=tmp_path / "work", env=settings(tmp_path / "runs"), check=True,
                   capture_output=True)
    (run_dir,) = (tmp_path / "runs").iterdir()
    events = (run_dir / "events.jsonl").read_text(encoding="utf-8")
    assert "made-on-the-fly-77" not in events
    assert "it is ********" in events
