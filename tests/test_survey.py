"""Surveys: questions and presets checked at load, answers checked at launch, options worked out
from an inventory or a file, and passwords never kept."""

# =============================================================================
# Imports
# =============================================================================

import json
import time

from http    import HTTPStatus
from pathlib import Path
from typing  import Any

import pytest

from antsible.activity       import ActivityLog
from antsible.auth.identity  import Identity
from antsible.config.loader  import load_config
from antsible.config.survey  import answers_problem, fill_references, questions_of, with_defaults
from antsible.config.watcher import ConfigWatcher
from antsible.routes.launch  import LaunchRoutes
from antsible.routes.orgs    import OrgRoutes
from antsible.projects       import ProjectFiles
from antsible.running        import Runner
from antsible.survey_options import SurveyOptions
from antsible.vault.store    import Vault

from test_config     import write
from test_routes_orgs import FakeAuth


# =============================================================================
# Constants
# =============================================================================

PLAYBOOK = """\
- name: Use the answers
  hosts: all
  gather_facts: false
  tasks:
    - name: Show
      ansible.builtin.debug:
        msg: "{{ environment_name }} {{ release | default('none') }}"
    - name: Say the word
      ansible.builtin.debug:
        msg: "word {{ launch_word | default('none') }}"
"""

INVENTORY = """\
[staging]
stage1
stage2
[production]
prod1
[all:vars]
ansible_connection=local
ansible_python_interpreter=/usr/local/bin/python3
"""

RELEASES = "releases:\n  - v1.0\n  - v1.1\n"

TEMPLATE = """\
name: Deploy
playbook: site.yml
inventory: inventory.ini
ask: [limit]
survey:
  environment_name:
    label: Environment
    type: choice
    options: [staging, production]
    default: staging
  servers:
    label: Servers
    type: multiple choice
    options: { inventory: hosts, of: "{{ answers.environment_name }}" }
  release:
    type: choice
    options: { file: releases.yml, key: releases }
  ticket:
    label: Change ticket
    type: text
    pattern: "CHG[0-9]{3}"
    required_when: { environment_name: production }
  db_password:
    label: Database password
    type: password
  workers:
    type: whole number
    min: 1
    max: 8
  urls:
    label: Addresses
    type: list
    pattern: "https://[^ ]+"
    max: 2
  launch_word:
    type: password
presets:
  hotfix:
    label: Staging hotfix
    answers: { environment_name: staging, release: v1.1 }
    limit: stage1
"""

ORG = """\
name: Web
members: [pam:sam]
grants:
  - to: pam:sam
    can: run
    on: projects
"""

SAM  = Identity("pam", "sam")
BODY = {"org": "web", "project": "site", "template": "deploy"}


# =============================================================================
# Helpers
# =============================================================================

def config_with(tmp_path: Path, template: str) -> Any:
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", ORG)
    write(root, "orgs/web/projects/site/project.yml",
          f"name: Site\nrepository: {{ path: {tmp_path / 'site'} }}\n")
    write(root, "orgs/web/projects/site/templates/deploy.yml", template)
    return load_config(root)


def problems_of(tmp_path: Path, template: str) -> list[str]:
    return [problem.message for problem in config_with(tmp_path, template).problems]


@pytest.fixture
def routes(tmp_path: Path) -> LaunchRoutes:
    site = tmp_path / "site"
    write(site, "site.yml", PLAYBOOK)
    write(site, "inventory.ini", INVENTORY)
    write(site, "releases.yml", RELEASES)
    config_with(tmp_path, TEMPLATE)
    watcher = ConfigWatcher(tmp_path / "antsible.d")
    assert watcher.config.problems == []
    auth: Any = FakeAuth()
    orgs   = OrgRoutes(watcher, ActivityLog(tmp_path / "state"), auth)
    files  = ProjectFiles(tmp_path / "state")
    runner = Runner(tmp_path / "runs", tmp_path / "state", Vault(tmp_path / "state", None),
                    files, lambda _: {})
    return LaunchRoutes(orgs, runner, SurveyOptions(runner, files, tmp_path / "state"))


def finished(routes: LaunchRoutes, run_id: str) -> None:
    for _ in range(300):
        record = routes.runner.record("web", run_id)
        if record is not None and record.state not in ("queued", "running"):
            return
        time.sleep(0.1)
    raise AssertionError("the run did not finish")


def template_of(routes: LaunchRoutes) -> Any:
    return routes.orgs.watcher.config.organizations["web"].projects["site"].templates["deploy"]


# =============================================================================
# Tests: config
# =============================================================================

def test_a_survey_and_its_presets_load_in_order(tmp_path: Path) -> None:
    config   = config_with(tmp_path, TEMPLATE)
    assert config.problems == []
    template = config.organizations["web"].projects["site"].templates["deploy"]
    assert [question.name for question in template.survey][:3] == \
        ["environment_name", "servers", "release"]
    assert template.question("servers").source["inventory"] == "hosts"
    assert template.presets["hotfix"].values == {"limit": "stage1"}


@pytest.mark.parametrize(("change", "message"), [
    ("  extra:\n    type: choice\n", "needs “options”"),
    ("  secret:\n    type: password\n    default: hunter2\n", "no default"),
    ("  ansible_host:\n    type: text\n", "changes how Ansible connects"),
    ("  early:\n    type: choice\n    options: { inventory: hosts, of: '{{ answers.later }}' }\n"
     "  later:\n    type: text\n", "asked before"),
    ("  size:\n    type: whole number\n    default: 2.5\n", "whole number"),
    ("  pick:\n    type: choice\n    options: { inventory: hosts, git: tags }\n",
     "where they come from"),
    ("  word:\n    type: text\n    pattern: '('\n", "not valid"),
    ("  flag:\n    type: yes or no\n    default: 'true'\n", "yes or no"),
    ("  flag:\n    type: yes or no\n    options: [a, b]\n", "Only a choice"),
    ("  flag:\n    type: yes or no\n    required: true\n", "cannot be required"),
    ("  flag:\n    type: yes or no\n    min: 1\n", "no limits"),
])
def test_survey_mistakes_are_reported(tmp_path: Path, change: str, message: str) -> None:
    head = "name: Deploy\nplaybook: site.yml\ninventory: inventory.ini\nsurvey:\n"
    assert any(message in problem for problem in problems_of(tmp_path, head + change))


def test_presets_cannot_hold_passwords_or_change_what_is_fixed(tmp_path: Path) -> None:
    text = TEMPLATE.replace("    limit: stage1\n", "    limit: stage1\n    check: true\n") \
                   .replace("release: v1.1 }", "release: v1.1, db_password: x, workers: 9 }")
    found = problems_of(tmp_path, text)
    assert any("never holds a password" in problem for problem in found)
    assert any("does not let “check”" in problem for problem in found)
    assert any("at most 8" in problem for problem in found)


# =============================================================================
# Tests: answers
# =============================================================================

def test_answers_follow_the_questions_rules(routes: LaunchRoutes) -> None:
    survey = template_of(routes).survey
    assert answers_problem(survey, with_defaults(survey, {})) is None
    assert "needs an answer" in str(answers_problem(survey, {"environment_name": "production"}))
    assert "expected form" in str(answers_problem(survey, {"environment_name": "production",
                                                           "ticket": "nope"}))
    assert "not one of the options" in str(answers_problem(survey, {"environment_name": "qa"}))
    assert "at most 8" in str(answers_problem(survey, {"workers": 9}))
    assert "whole number" in str(answers_problem(survey, {"workers": 1.5}))
    assert "one line" in str(answers_problem(survey, {"db_password": "a\nb"}))
    assert answers_problem(survey, {"urls": ["https://a", "https://b"]}) is None
    assert "expected form" in str(answers_problem(survey, {"urls": ["ftp://a"]}))
    assert "at most 2" in str(answers_problem(survey, {"urls": ["https://a"] * 3}))
    assert "list of text" in str(answers_problem(survey, {"urls": "https://a"}))
    assert fill_references("{{ answers.a }}-{{answers.b}}", {"a": "x", "b": ["y", "z"]}) == "x-y,z"


# =============================================================================
# Tests: options
# =============================================================================

def test_options_come_from_the_inventory_and_follow_earlier_answers(routes: LaunchRoutes) -> None:
    ask = {**BODY, "question": "servers"}
    staging    = {**ask, "answers": {"environment_name": "staging"}}
    production = {**ask, "answers": {"environment_name": "production"}}
    assert routes.survey_options(SAM, None, staging).body == \
        {"options": ["stage1", "stage2"], "error": ""}
    assert routes.survey_options(SAM, None, production).body["options"] == ["prod1"]


def test_options_come_from_a_file_in_the_project(routes: LaunchRoutes) -> None:
    reply = routes.survey_options(SAM, None, {**BODY, "question": "release"})
    assert reply.body == {"options": ["v1.0", "v1.1"], "error": ""}


# =============================================================================
# Tests: launching
# =============================================================================

def test_answers_are_kept_with_the_run_but_passwords_are_not(routes: LaunchRoutes,
                                                             tmp_path: Path) -> None:
    secret = "never-kept-password-canary"
    reply  = routes.launch(SAM, None, {**BODY, "preset": "hotfix", "answers": {
        "environment_name": "staging", "servers": ["stage2"], "release": "v1.0",
        "db_password": secret}})
    assert reply.status == HTTPStatus.ACCEPTED, reply.body
    run_id = reply.body["run"]
    finished(routes, run_id)
    record = routes.runner.record("web", run_id)
    assert record is not None and record.state == "finished"
    assert record.asked["answers"]["servers"] == ["stage2"]
    assert record.asked["secret_answers"] == ["db_password"]
    assert record.asked["preset"] == "hotfix"
    kept = [path for path in tmp_path.rglob("*")
            if path.is_file() and secret.encode() in path.read_bytes()]
    assert kept == []
    events = (tmp_path / "runs" / run_id / "events.jsonl").read_text()
    assert "staging v1.0" in events


def test_answers_must_be_options_offered_now(routes: LaunchRoutes) -> None:
    reply = routes.launch(SAM, None, {**BODY, "answers": {"servers": ["prod1"]}})
    assert reply.status == HTTPStatus.UNPROCESSABLE_ENTITY
    assert "not one of the options now" in reply.body["error"]
    unknown = routes.launch(SAM, None, {**BODY, "answers": {"surprise": 1}})
    assert "no survey question" in unknown.body["error"]


def test_a_run_given_a_password_cannot_simply_run_again(routes: LaunchRoutes) -> None:
    given = {**BODY, "answers": {"db_password": "x-long-enough"}}
    first = routes.launch(SAM, None, given).body["run"]
    finished(routes, first)
    reply = routes.again(SAM, None, {"org": "web", "run": first})
    assert reply.status == HTTPStatus.CONFLICT
    plain = routes.launch(SAM, None, {**BODY, "answers": {"release": "v1.1"}}).body["run"]
    finished(routes, plain)
    again = routes.again(SAM, None, {"org": "web", "run": plain})
    assert again.status == HTTPStatus.ACCEPTED
    record = routes.runner.record("web", again.body["run"])
    assert record is not None and record.asked["answers"]["release"] == "v1.1"
    finished(routes, again.body["run"])


def test_templates_list_their_survey_and_presets(routes: LaunchRoutes) -> None:
    listed = routes.templates_of(SAM, "web").body[0]
    servers = next(question for question in listed["survey"] if question["name"] == "servers")
    assert servers["worked_out"] and servers["depends_on"] == ["environment_name"]
    assert listed["presets"][0]["label"] == "Staging hotfix"
    # The environment its project runs in, for Launch's link to it.
    assert listed["environment"] == {"slug": "default", "name": "Default"}
    assert json.dumps(listed)


def test_survey_passwords_are_masked_whatever_they_are_called(routes: LaunchRoutes,
                                                              tmp_path: Path) -> None:
    word  = "plainly-named-secret-canary"
    reply = routes.launch(SAM, None, {**BODY, "answers": {"launch_word": word,
                                                          "urls": ["https://example.test"]}})
    run_id = reply.body["run"]
    finished(routes, run_id)
    events = (tmp_path / "runs" / run_id / "events.jsonl").read_text()
    assert "word ********" in events
    assert word not in events
    record = routes.runner.record("web", run_id)
    assert record is not None and record.asked["answers"]["urls"] == ["https://example.test"]


def test_a_password_answer_must_be_long_enough_to_hide() -> None:
    from antsible.config.model  import Question
    from antsible.config.survey import answer_problem
    question = Question(name="pin", label="PIN", help="", type="password", default=None,
                        required=True, required_when={}, minimum=None, maximum=None, pattern="",
                        options=None, source=None)
    assert "4 characters" in (answer_problem(question, "abc") or "")
    assert answer_problem(question, "abcd") is None


def test_a_yes_or_no_answer_is_a_real_boolean() -> None:
    survey = questions_of({"flag": {"type": "yes or no"},
                           "on": {"type": "yes or no", "default": True}})
    assert with_defaults(survey, {}) == {"flag": False, "on": True}
    assert with_defaults(survey, {"on": False}) == {"flag": False, "on": False}
    assert answers_problem(survey, {"flag": True, "on": False}) is None
    for wrong in ("true", "no", 1, 0, [True]):
        assert "yes or no" in str(answers_problem(survey, {"flag": wrong}))
