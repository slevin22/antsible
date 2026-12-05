"""Running workflows: steps start when what they wait for has happened, failures are handled or
fail the run, steps that can never start are not needed, and runs can be cancelled."""

# =============================================================================
# Imports
# =============================================================================

import json
import time

from http    import HTTPStatus
from pathlib import Path
from typing  import Any

import pytest

from antsible.activity         import ActivityLog
from antsible.auth.identity    import Identity
from antsible.config.model     import Step
from antsible.config.watcher   import ConfigWatcher
from antsible.routes.launch    import LaunchRoutes
from antsible.routes.orgs      import OrgRoutes
from antsible.projects         import ProjectFiles
from antsible.running          import Runner
from antsible.survey_options   import SurveyOptions
from antsible.vault.store      import Vault
from antsible.workflow_engine  import (StepState, WorkflowRecord, carried_over, does_of,
                                       readiness)
from antsible.routes.workflows import WorkflowRoutes

from test_config     import write
from test_routes_orgs import FakeAuth


# =============================================================================
# Constants
# =============================================================================

PLAYBOOK = """\
- name: Step
  hosts: all
  gather_facts: false
  tasks:
    - name: Wait if asked
      ansible.builtin.command: "sleep {{ pause | default(0) }}"
      changed_when: false
    - name: Fail if asked
      ansible.builtin.fail:
        msg: asked to fail
      when: fail | default(false) | bool
    - name: Say the release
      ansible.builtin.debug:
        msg: "release {{ release | default('none') }}"
"""

# Gives values for the steps after it, one of them a secret and one Ansible's own.
GIVES = """\
- name: Give
  hosts: all
  gather_facts: false
  tasks:
    - name: Hand on
      ansible.builtin.set_stats:
        data:
          release: "2.5"
          hosts_done: [a, b]
          db_password: hunter2hunter2
          ansible_become: true
"""

# Fails while a marker file is there, so a run can fail and then be resumed.
FLAKY = """\
- name: Flaky
  hosts: all
  gather_facts: false
  tasks:
    - name: Look for the marker
      ansible.builtin.stat:
        path: "{{ marker }}"
      register: found
    - name: Fail while it is there
      ansible.builtin.fail:
        msg: the marker is there
      when: found.stat.exists
"""

# A template that lets nothing be changed at launch.
STRICT = """\
name: Strict
playbook: site.yml
inventory: inventory.ini
"""

GIVER = """\
name: Give
playbook: give.yml
inventory: inventory.ini
"""

INVENTORY = "localhost ansible_connection=local ansible_python_interpreter=/usr/local/bin/python3\n"

TEMPLATE = """\
name: Step
playbook: site.yml
inventory: inventory.ini
ask: [vars]
survey:
  release: { type: text }
"""

ORG = """\
name: Web
members: [pam:sam, pam:viewer, pam:editor, pam:runner]
grants:
  - to: pam:runner
    can: run
    on: projects
  - to: pam:sam
    can: run
    on: projects
  - to: pam:editor
    can: edit
    on: projects
  - to: pam:viewer
    can: view
    on: projects
"""

WORKFLOWS = {
    "release": """\
name: Release
survey:
  release: { type: text, required: true }
steps:
  first:
    run: step
    answers: { release: "{{ workflow.release }}" }
  second:
    run: step
    after: first
  rescue:
    run: step
    after: { first: failed }
""",
    "handled": """\
name: Handled
steps:
  breaks:
    run: step
    vars: { fail: true }
  rescue:
    run: step
    after: { breaks: failed }
  never:
    run: step
    after: breaks
""",
    "limited": """\
name: Limited
require_limit: true
steps:
  only:
    run: step
""",
    "limited-ok": """\
name: Limited ok
require_limit: true
steps:
  only:
    run: hosted
    limit: localhost
""",
    "unhandled": """\
name: Unhandled
steps:
  breaks:
    run: step
    vars: { fail: true }
""",
    "branches": """\
name: Branches
survey:
  env: { type: choice, options: [staging, production], default: staging }
steps:
  route:
    switch: workflow.env
    cases: [staging, production]
  stage:
    run: step
    after: { route: staging }
  prod:
    run: step
    after: { route: production }
  notify:
    run: step
    when: "{{ workflow.env == 'production' }}"
  tail:
    run: step
    after: { notify: finished }
""",
    "gated": """\
name: Gated
steps:
  ask:
    approve: [pam:sam, pam:viewer]
    message: Ship it?
    wait: 60
  ship:
    run: step
    after: ask
""",
    "tells": """\
name: Tells
survey:
  pw: { type: password }
  release: { type: text }
steps:
  write:
    email: { to: [ops@example.com], subject: "Release {{ workflow.release }}" }
""",
    "spells": """\
name: Spells
survey:
  pw: { type: password }
steps:
  guess:
    switch: workflow.pw[0]
    cases: [h, x]
  echo:
    run: step
    when: "{{ [1] | map(workflow.pw) | list }}"
""",
    "hands": """\
name: Hands
steps:
  give:
    run: give
  takes:
    run: step
    after: give
  later:
    run: step
    after: takes
  locked:
    run: strict
    after: give
  own:
    run: step
    after: give
    vars: { release: mine }
""",
    "flaky": """\
name: Flaky
survey:
  pw: { type: password }
steps:
  first:
    run: step
  breaks:
    run: flaky
    after: first
  rescue:
    run: step
    after: { breaks: failed }
  second:
    run: step
    after: breaks
""",
    "nested": """\
name: Nested
steps:
  give:
    run: give
  inner:
    workflow: kid
    after: give
  tail:
    run: strict
    after: inner
""",
    "kid": """\
name: Kid
steps:
  takes:
    run: step
""",
    "slow": """\
name: Slow
steps:
  wait:
    run: step
    vars: { pause: 30 }
  after:
    run: step
    after: wait
""",
}

SAM    = Identity("pam", "sam")
VIEWER = Identity("pam", "viewer")
EDITOR = Identity("pam", "editor")


# =============================================================================
# Helpers
# =============================================================================

@pytest.fixture
def routes(tmp_path: Path) -> WorkflowRoutes:
    site = tmp_path / "site"
    write(site, "site.yml", PLAYBOOK)
    write(site, "give.yml", GIVES)
    write(site, "flaky.yml", FLAKY)
    write(site, "inventory.ini", INVENTORY)
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", ORG)
    write(root, "orgs/web/projects/site/project.yml",
          f"name: Site\nrepository: {{ path: {site} }}\n")
    write(root, "orgs/web/projects/site/templates/step.yml", TEMPLATE)
    write(root, "orgs/web/projects/site/templates/hosted.yml",
          TEMPLATE.replace("name: Step", "name: Hosted")
                  .replace("ask: [vars]", "ask: [vars, limit]"))
    write(root, "orgs/web/projects/site/templates/strict.yml", STRICT)
    write(root, "orgs/web/projects/site/templates/give.yml", GIVER)
    write(root, "orgs/web/projects/site/templates/flaky.yml",
          f"name: Flaky\nplaybook: flaky.yml\ninventory: inventory.ini\n"
          f"vars: {{ marker: {tmp_path / 'marker'} }}\n")
    for name, text in WORKFLOWS.items():
        write(root, f"orgs/web/projects/site/workflows/{name}.yml", text)
    watcher = ConfigWatcher(root)
    assert watcher.config.problems == []
    auth: Any = FakeAuth()
    orgs   = OrgRoutes(watcher, ActivityLog(tmp_path / "state"), auth)
    files  = ProjectFiles(tmp_path / "state")
    runner = Runner(tmp_path / "runs", tmp_path / "state", Vault(tmp_path / "state", None),
                    files, lambda _: {})
    launches = LaunchRoutes(orgs, runner, SurveyOptions(runner, files, tmp_path / "state"))
    return WorkflowRoutes(launches, tmp_path / "state")


def launch(routes: WorkflowRoutes, name: str, answers: dict[str, Any] | None = None) -> str:
    reply = routes.launch(SAM, None, {"org": "web", "project": "site", "workflow": name,
                                      "answers": answers or {}})
    assert reply.status == HTTPStatus.ACCEPTED, reply.body
    return str(reply.body["run"])


def ended(routes: WorkflowRoutes, run_id: str, seconds: float = 90) -> dict[str, Any]:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        body = routes.run_of(SAM, "web", run_id).body
        if body["state"] != "running":
            return body
        time.sleep(0.2)
    raise AssertionError("the workflow run did not end")


def states(body: dict[str, Any]) -> dict[str, str]:
    return {name: step["state"] for name, step in body["steps"].items()}


# =============================================================================
# Tests
# =============================================================================

def test_steps_wait_for_what_they_name() -> None:
    step = Step("c", "run", "t", {"a": "succeeded", "b": "failed"}, "all", {}, {})
    assert readiness(step, {"a": "running", "b": "waiting"}) is None
    assert readiness(step, {"a": "succeeded", "b": "failed"}) is True
    assert readiness(step, {"a": "failed", "b": "running"}) is False
    either = Step("c", "run", "t", {"a": "succeeded", "b": "failed"}, "any", {}, {})
    assert readiness(either, {"a": "failed", "b": "running"}) is None
    assert readiness(either, {"a": "failed", "b": "failed"}) is True
    assert readiness(either, {"a": "failed", "b": "succeeded"}) is False


def test_a_workflow_runs_its_steps_in_order(routes: WorkflowRoutes, tmp_path: Path) -> None:
    body = ended(routes, launch(routes, "release", {"release": "v7"}))
    assert body["state"] == "succeeded"
    assert states(body) == {"first": "succeeded", "second": "succeeded", "rescue": "not needed"}
    first = body["steps"]["first"]["run"]
    assert "release v7" in (tmp_path / "runs" / first / "events.jsonl").read_text()
    record = routes.launches.runner.record("web", first)
    assert record is not None and record.extra == {"workflow_run": body["run_id"], "step": "first"}
    assert body["started_at"] <= body["steps"]["second"]["started"]


def test_a_handled_failure_lets_the_workflow_succeed(routes: WorkflowRoutes) -> None:
    body = ended(routes, launch(routes, "handled"))
    assert states(body) == {"breaks": "failed", "rescue": "succeeded", "never": "not needed"}
    assert body["state"] == "succeeded"
    assert ended(routes, launch(routes, "unhandled"))["state"] == "failed"


def test_set_stats_is_handed_on_to_the_steps_after(routes: WorkflowRoutes,
                                                   tmp_path: Path) -> None:
    body = ended(routes, launch(routes, "hands"))
    assert body["state"] == "succeeded", body
    give = body["steps"]["give"]
    assert give["stats"] == {"release": "2.5", "hosts_done": ["a", "b"]}
    # A masked value and Ansible's own variables are never handed on.
    assert sorted(give["stats_withheld"]) == ["ansible_become", "db_password"]
    def said(step: str) -> str:
        return (tmp_path / "runs" / body["steps"][step]["run"] / "events.jsonl").read_text()
    # To a template that lets variables be set at launch, and on past the next step.
    assert "release 2.5" in said("takes") and "release 2.5" in said("later")
    # Never to one that does not: a playbook's output does not change what its author locked.
    assert "release none" in said("locked")
    locked = body["steps"]["locked"]
    assert locked["not_received"] == ["hosts_done", "release"]
    assert "does not let variables be set" in locked["not_received_why"]
    # A step's own variables win.
    assert "release mine" in said("own")


def test_a_failed_run_resumes_from_where_it_went_wrong(routes: WorkflowRoutes,
                                                       tmp_path: Path) -> None:
    (tmp_path / "marker").write_text("")
    old = ended(routes, launch(routes, "flaky", {"pw": "a long secret 1"}))
    assert states(old) == {"first": "succeeded", "breaks": "failed", "rescue": "succeeded",
                           "second": "not needed"}
    view = routes.run_of(SAM, "web", old["run_id"]).body
    assert view["can_resume"] and view["asks_again"] == ["pw"]
    body = {"org": "web", "run": old["run_id"]}
    # Its passwords were never kept, so they are given again.
    assert routes.resume(SAM, None, body).status == HTTPStatus.UNPROCESSABLE_ENTITY
    assert routes.resume(VIEWER, None, {**body, "answers": {"pw": "x" * 12}}).status == \
        HTTPStatus.NOT_FOUND
    (tmp_path / "marker").unlink()
    # Someone else may resume it only if they may edit the workflow.
    runner = Identity("pam", "runner")
    assert routes.resume(runner, None, {**body, "answers": {"pw": "a long secret 1"}}).status \
        == HTTPStatus.FORBIDDEN
    reply = routes.resume(SAM, None, {**body, "answers": {"pw": "a long secret 1"}})
    assert reply.status == HTTPStatus.ACCEPTED, reply.body
    new = ended(routes, str(reply.body["run"]))
    assert new["resumed_from"] == old["run_id"] and new["state"] == "succeeded"
    # The step that went well is kept, run and all; the rescue ran only because of the failure.
    assert new["steps"]["first"]["run"] == old["steps"]["first"]["run"]
    assert "Kept from" in new["steps"]["first"]["message"]
    assert states(new) == {"first": "succeeded", "breaks": "succeeded", "rescue": "not needed",
                           "second": "succeeded"}
    # A run that went well has nothing to resume.
    again = routes.resume(SAM, None, {"org": "web", "run": new["run_id"],
                                      "answers": {"pw": "a long secret 1"}})
    assert again.status == HTTPStatus.CONFLICT


def test_a_step_runs_another_workflow(routes: WorkflowRoutes, tmp_path: Path) -> None:
    body = ended(routes, launch(routes, "nested"))
    assert body["state"] == "succeeded", body
    inner = body["steps"]["inner"]
    child = routes.run_of(SAM, "web", inner["run"]).body
    assert child["parent"] == body["run_id"] and child["parent_step"] == "inner"
    assert child["depth"] == 1 and child["state"] == "succeeded"
    # What the steps before it handed on reaches the child's run steps.
    takes = child["steps"]["takes"]["run"]
    assert "release 2.5" in (tmp_path / "runs" / takes / "events.jsonl").read_text()
    assert body["steps"]["tail"]["state"] == "succeeded"


def test_resuming_never_keeps_an_approval_or_a_step_that_changed(routes: WorkflowRoutes) -> None:
    workflow = routes.orgs.watcher.config.organizations["web"].projects["site"].workflows["gated"]
    ask, ship = workflow.steps
    old = WorkflowRecord("wf-old", "web", "site", "gated", "pam:sam", {}, [], "", "failed", "",
                         {"ask": StepState("succeeded", does=does_of(ask)),
                          "ship": StepState("failed", does=does_of(ship))})
    assert carried_over(workflow, old) == {}
    release = routes.orgs.watcher.config.organizations["web"].projects["site"].workflows["release"]
    first = release.steps[0]
    same = WorkflowRecord("wf-old", "web", "site", "release", "pam:sam", {}, [], "", "failed",
                          "", {"first": StepState("succeeded", does=does_of(first))})
    assert list(carried_over(release, same)) == ["first"]
    changed = WorkflowRecord("wf-old", "web", "site", "release", "pam:sam", {}, [], "", "failed",
                             "", {"first": StepState("succeeded", does="run:something-else")})
    assert carried_over(release, changed) == {}


def test_a_workflow_run_can_be_cancelled(routes: WorkflowRoutes) -> None:
    run_id = launch(routes, "slow")
    deadline = time.monotonic() + 30
    while states(routes.run_of(SAM, "web", run_id).body)["wait"] != "running":
        assert time.monotonic() < deadline, "the first step never started"
        time.sleep(0.1)
    # A run still going cannot be deleted.
    going = routes.delete(EDITOR, None, {"org": "web", "run": run_id})
    assert going.status == HTTPStatus.CONFLICT
    reply = routes.cancel(SAM, None, {"org": "web", "run": run_id})
    assert reply.status == HTTPStatus.OK
    body = ended(routes, run_id, seconds=30)
    assert body["state"] == "cancelled" and body["cancelled_by"] == "pam:sam"
    assert states(body) == {"wait": "cancelled", "after": "not needed"}
    assert not body["can_delete"]
    for refused in (VIEWER, SAM):  # Deleting runs takes edit.
        assert routes.delete(refused, None, {"org": "web", "run": run_id}).status == \
            HTTPStatus.NOT_FOUND
    assert routes.delete(EDITOR, None, {"org": "web", "run": run_id}).status == HTTPStatus.OK
    assert routes.run_of(SAM, "web", run_id).status == HTTPStatus.NOT_FOUND


def test_who_may_do_what(routes: WorkflowRoutes) -> None:
    listed = routes.workflows_of(VIEWER, "web").body
    assert {item["slug"] for item in listed} == set(WORKFLOWS)
    assert not any(item["can_launch"] for item in listed)
    refused = routes.launch(VIEWER, None, {"org": "web", "project": "site", "workflow": "release"})
    assert refused.status == HTTPStatus.NOT_FOUND
    missing = routes.launch(SAM, None, {"org": "web", "project": "site", "workflow": "release"})
    assert missing.status == HTTPStatus.UNPROCESSABLE_ENTITY


def test_a_switch_picks_a_branch_and_a_false_condition_skips(routes: WorkflowRoutes) -> None:
    body = ended(routes, launch(routes, "branches"))
    assert states(body) == {"route": "succeeded", "stage": "succeeded", "prod": "not needed",
                            "notify": "skipped", "tail": "succeeded"}
    assert body["steps"]["route"]["route"] == "staging"
    assert body["state"] == "succeeded"
    other = ended(routes, launch(routes, "branches", {"env": "production"}))
    assert states(other)["prod"] == "succeeded" and states(other)["notify"] == "succeeded"


def waiting_for(routes: WorkflowRoutes, person: Identity, run_id: str) -> dict[str, Any]:
    for _ in range(100):
        found = [item for item in routes.approvals_of(person, "web").body["approvals"]
                 if item["run"] == run_id]
        if found:
            return found[0]
        time.sleep(0.1)
    raise AssertionError("the approval never came")


def test_an_approval_waits_and_only_someone_else_may_give_it(routes: WorkflowRoutes) -> None:
    run_id = launch(routes, "gated")
    mine   = waiting_for(routes, SAM, run_id)
    assert mine["message"] == "Ship it?" and mine["own"] and not mine["can_answer"]
    refused = routes.decide(SAM, None, {"org": "web", "run": run_id, "step": "ask",
                                        "approve": True})
    assert refused.status == HTTPStatus.FORBIDDEN and "someone else" in refused.body["error"]
    assert waiting_for(routes, VIEWER, run_id)["can_answer"]
    # The approval can show before the run's record says so; the page asks again, as this does.
    listed: dict[str, Any] = {}
    for _ in range(100):
        listed = next((run for run in routes.runs_of(SAM, "web").body if run["id"] == run_id
                       and run["step"] and run["step"]["waiting_for_approval"]), {})
        if listed:
            break
        time.sleep(0.1)
    assert listed["project"] == "site" and listed["workflow_slug"] == "gated"
    assert listed["step"] == {"name": "ask", "state": "waiting for approval",
                              "waiting_for_approval": True}
    assert routes.approvals_of(VIEWER, "web").body["decided"] == []
    given = routes.decide(VIEWER, None, {"org": "web", "run": run_id, "step": "ask",
                                         "approve": True, "reason": "Looks fine"})
    assert given.status == HTTPStatus.OK
    body = ended(routes, run_id)
    assert states(body) == {"ask": "succeeded", "ship": "succeeded"}
    assert body["steps"]["ask"]["message"] == "Approved by pam:viewer."
    entries = routes.orgs.activity.latest("web")
    assert any(entry["action"] == "approval.approved" for entry in entries)
    [done] = routes.approvals_of(SAM, "web").body["decided"]
    assert (done["decision"], done["by"], done["reason"], done["step"]) == (
        "approved", "pam:viewer", "Looks fine", "ask")


def test_a_token_answers_an_approval_only_where_it_may_run_the_workflow(
        routes: WorkflowRoutes) -> None:
    from antsible.auth.identity import TokenScope
    run_id = launch(routes, "gated")
    waiting_for(routes, VIEWER, run_id)
    # The viewer is a named approver, but a token of theirs (made to view) never approves.
    token = Identity("pam", "viewer", frozenset(), TokenScope("t1", "bot", "web", "view"))
    assert not waiting_for(routes, token, run_id)["can_answer"]
    refused = routes.decide(token, None, {"org": "web", "run": run_id, "step": "ask",
                                          "approve": True})
    assert refused.status == HTTPStatus.FORBIDDEN
    # A token for another organization does not reach this one at all.
    elsewhere = Identity("pam", "viewer", frozenset(), TokenScope("t2", "bot", "data", "admin"))
    assert routes.orgs.member_of(elsewhere, "web") is None
    assert routes.orgs.organizations_for(elsewhere) == []
    routes.decide(VIEWER, None, {"org": "web", "run": run_id, "step": "ask", "approve": False})


def test_a_denied_approval_fails_with_its_reason(routes: WorkflowRoutes) -> None:
    run_id = launch(routes, "gated")
    waiting_for(routes, VIEWER, run_id)
    routes.decide(VIEWER, None, {"org": "web", "run": run_id, "step": "ask", "approve": False,
                                 "reason": "Not on a Friday"})
    body = ended(routes, run_id)
    assert body["state"] == "failed" and states(body)["ship"] == "not needed"
    assert body["steps"]["ask"]["message"] == "Denied by pam:viewer: Not on a Friday"


def test_an_unanswered_approval_is_denied_when_its_time_runs_out(routes: WorkflowRoutes) -> None:
    run_id = launch(routes, "gated")
    waiting_for(routes, VIEWER, run_id)
    live = routes.engine._live[run_id]
    live.steps["ask"].approval["asked_at"] -= 61 * 60
    body = ended(routes, run_id)
    assert body["steps"]["ask"]["message"].startswith("Denied by antsible: Nobody answered")


def test_an_email_step_never_sees_the_workflows_passwords(routes: WorkflowRoutes) -> None:
    seen: list[dict[str, Any]] = []
    routes.engine.call_out = lambda _record, step, readable: (seen.append(readable) or True,
                                                              f"{step.action} sent")
    run_id = launch(routes, "tells", {"pw": "hunter22-secret", "release": "v7"})
    body = ended(routes, run_id)
    assert body["steps"]["write"]["message"] == "email sent"
    assert seen[0]["workflow"] == {"release": "v7"}
    assert "hunter22-secret" not in str(seen)


def test_conditions_and_switches_never_read_the_workflows_passwords(routes: WorkflowRoutes) -> None:
    run_id = launch(routes, "spells", {"pw": "hunter22-secret"})
    body   = ended(routes, run_id)
    # The switch cannot read the password at all, so it chooses no letter of it.
    assert body["steps"]["guess"]["route"] != "h"
    assert "hunter22-secret" not in json.dumps(body)


def test_a_workflow_that_needs_a_limit_stops_a_step_that_has_none(routes: WorkflowRoutes) -> None:
    body = ended(routes, launch(routes, "limited"))
    assert states(body) == {"only": "failed"}
    assert "needs a limit on every step" in body["steps"]["only"]["message"]
    given = ended(routes, launch(routes, "limited-ok"))
    assert states(given) == {"only": "succeeded"}
