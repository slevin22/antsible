"""Launch routes: only what a template allows changes, the selection check, and running again."""

# =============================================================================
# Imports
# =============================================================================

import time

from http    import HTTPStatus
from pathlib import Path
from typing  import Any

import pytest

from antsible.activity       import ActivityLog
from antsible.auth.identity  import Identity
from antsible.config.watcher import ConfigWatcher
from antsible.routes.launch  import LaunchRoutes, launch_values
from antsible.routes.orgs    import OrgRoutes
from antsible.projects       import ProjectFiles
from antsible.running        import Runner, parse_listing
from antsible.vault.store    import Vault

from test_config     import write
from test_routes_orgs import FakeAuth


# =============================================================================
# Constants
# =============================================================================

PLAYBOOK = """\
- name: Say hello
  hosts: web
  gather_facts: false
  tasks:
    - name: Hello
      ansible.builtin.debug:
        msg: hello
      tags: [greet]
"""

INVENTORY = """\
[web]
web1
web2
web3
[web:vars]
ansible_connection=local
ansible_python_interpreter=/usr/local/bin/python3
"""

ORG = """\
name: Web
members: [pam:sam, pam:viewer, pam:editor]
grants:
  - to: pam:editor
    can: edit
    on: projects
  - to: pam:sam
    can: run
    on: projects
  - to: pam:viewer
    can: view
    on: projects
"""

TEMPLATE = """\
name: Hello
playbook: site.yml
inventory: inventory.ini
limit: web1
ask: [limit, vars]
"""

SAM    = Identity("pam", "sam")
EDITOR = Identity("pam", "editor")
VIEWER = Identity("pam", "viewer")
BODY   = {"org": "web", "project": "site", "template": "hello"}


# =============================================================================
# Helpers
# =============================================================================

@pytest.fixture
def routes(tmp_path: Path) -> LaunchRoutes:
    site = tmp_path / "site"
    write(site, "site.yml", PLAYBOOK)
    write(site, "inventory.ini", INVENTORY)
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", ORG)
    write(root, "orgs/web/projects/site/project.yml",
          f"name: Site\nrepository: {{ path: {site} }}\n")
    write(root, "orgs/web/projects/site/templates/hello.yml", TEMPLATE)
    write(root, "orgs/web/projects/site/templates/closed.yml",
          "name: Closed\nplaybook: site.yml\ninventory: inventory.ini\n")
    watcher = ConfigWatcher(root)
    assert watcher.config.problems == []
    auth: Any = FakeAuth()
    orgs   = OrgRoutes(watcher, ActivityLog(tmp_path / "state"), auth)
    runner = Runner(tmp_path / "runs", tmp_path / "state", Vault(tmp_path / "state", None),
                    ProjectFiles(tmp_path / "state"), lambda _: {})
    return LaunchRoutes(orgs, runner)


def finished(routes: LaunchRoutes, run_id: str) -> str:
    for _ in range(300):
        record = routes.runner.record("web", run_id)
        if record is not None and record.state not in ("queued", "running"):
            return record.state
        time.sleep(0.1)
    raise AssertionError("the run did not finish")


# =============================================================================
# Tests
# =============================================================================

def test_only_values_the_template_asks_for_may_change(routes: LaunchRoutes) -> None:
    template = routes.orgs.watcher.config.organizations["web"].projects["site"].templates["hello"]
    assert launch_values(template, {"limit": "web2"})["limit"] == "web2"  # type: ignore[index]
    assert "does not let" in str(launch_values(template, {"check": True}))
    assert "one line" in str(launch_values(template, {"limit": "a\nb"}))
    assert "plain" in str(launch_values(template, {"vars": {"bad name": 1}}))
    assert launch_values(template, {"check": False})["check"] is False  # type: ignore[index]


def test_variables_typed_as_yaml_are_read_as_config_is(routes: LaunchRoutes) -> None:
    template = routes.orgs.watcher.config.organizations["web"].projects["site"].templates["hello"]
    typed  = "release: v1\nforce: true\nports:\n  - 80\n  - 443\n"
    values = launch_values(template, {"vars": typed})
    assert isinstance(values, dict)
    assert values["vars"]["release"] == "v1"
    assert values["vars"]["force"] is True
    assert values["vars"]["ports"] == [80, 443]
    # YAML 1.2 booleans, as config reads them: "yes" stays text.
    assert launch_values(template, {"vars": "answer: yes"})["vars"]["answer"] == "yes"  # type: ignore[index]
    assert "line 2" in str(launch_values(template, {"vars": "ok: 1\nnope: [unclosed"}))
    assert "name: value" in str(launch_values(template, {"vars": "- just\n- a list"}))
    assert "not allowed" in str(launch_values(template, {"vars": "x: !!python/name:os.system ''"}))
    assert "plain" in str(launch_values(template, {"vars": "bad name: 1"}))
    # Empty text changes nothing.
    assert launch_values(template, {"vars": ""})["vars"] == dict(template.vars)  # type: ignore[index]


def test_variables_are_checked_as_typed_with_the_line_at_fault(routes: LaunchRoutes) -> None:
    def check(text: str) -> dict[str, Any]:
        reply = routes.check_variables(SAM, None, {**BODY, "text": text})
        assert reply.status == HTTPStatus.OK
        return reply.body  # type: ignore[return-value]

    assert check("release: v1\nports: [80, 443]") == {"problem": "", "line": None}
    assert check("") == {"problem": "", "line": None}
    unreadable = check("ok: 1\nnope: [unclosed")
    assert unreadable["line"] == 2
    assert unreadable["problem"].startswith("Line 2: This is not valid YAML")
    assert check("- a list")["problem"].startswith("Variables should be YAML names")
    plain = "Variables need plain names and plain values."
    assert check("ok: 1\nbad name: 2") == {"problem": f"Line 2: {plain}", "line": 2}
    refused = check("release: v1\nansible_ssh_common_args: -o ProxyCommand=x")
    assert refused["line"] == 2
    assert refused["problem"].startswith("Line 2: These change how Ansible connects")
    assert "ansible_ssh_common_args" in refused["problem"]


def test_checking_variables_needs_the_right_to_launch(routes: LaunchRoutes) -> None:
    reply = routes.check_variables(VIEWER, None, {**BODY, "text": "a: 1"})
    assert reply.status in (HTTPStatus.FORBIDDEN, HTTPStatus.NOT_FOUND)


def test_the_selection_check_lists_the_hosts_a_launch_would_target(routes: LaunchRoutes) -> None:
    reply = routes.preview(SAM, None, {**BODY, "values": {"limit": "web2,web3"}})
    assert sorted(reply.body["hosts"]) == ["web2", "web3"]
    assert reply.body["tags"] == ["greet"]
    assert routes.preview(SAM, None, BODY).body["hosts"] == ["web1"]


def test_launching_needs_run_and_is_recorded(routes: LaunchRoutes, tmp_path: Path) -> None:
    assert routes.launch(VIEWER, None, BODY).status == HTTPStatus.NOT_FOUND
    reply = routes.launch(SAM, None, {**BODY, "values": {"vars": {"release": "v1"}}})
    assert reply.status == HTTPStatus.ACCEPTED
    run_id = reply.body["run"]
    assert finished(routes, run_id) == "finished"
    actions = [entry["action"] for entry in ActivityLog(tmp_path / "state").latest("web")]
    assert actions[:2] == ["template.launch", "refused"]


def test_an_editor_may_give_extra_variables_where_others_may_not(routes: LaunchRoutes) -> None:
    body = {**BODY, "template": "closed", "values": {"vars": {"release": "v2"}}}
    refused = routes.launch(SAM, None, body)
    assert refused.status == HTTPStatus.UNPROCESSABLE_ENTITY and "does not let" in \
        refused.body["error"]
    assert routes.launch(EDITOR, None, body).status == HTTPStatus.ACCEPTED
    # Ansible's own connection variables stay refused, editor or not.
    sneaky = {**body, "values": {"vars": {"ansible_ssh_common_args": "-o ProxyCommand=x"}}}
    assert routes.launch(EDITOR, None, sneaky).status == HTTPStatus.UNPROCESSABLE_ENTITY


def test_running_again_repeats_what_was_asked(routes: LaunchRoutes) -> None:
    first = routes.launch(SAM, None, {**BODY, "values": {"limit": "web3"}}).body["run"]
    finished(routes, first)
    again = routes.again(SAM, None, {"org": "web", "run": first})
    assert again.status == HTTPStatus.ACCEPTED
    second = routes.runner.record("web", again.body["run"])
    assert second is not None and second.asked["limit"] == "web3"
    assert routes.launch_of_run(VIEWER, "web", first).body["can_again"] is False
    assert routes.again(VIEWER, None, {"org": "web", "run": first}).status == HTTPStatus.NOT_FOUND


def test_listings_from_ansible_are_read_across_plays() -> None:
    text = """\
  play #1 (web): Web\tTAGS: []
    pattern: ['web']
    hosts (2):
      web1
      web2
      TASK TAGS: [deploy, greet]
  play #2 (db): Db\tTAGS: []
    pattern: ['db']
    hosts (1):
      db1
      TASK TAGS: []
"""
    assert parse_listing(text) == (["web1", "web2", "db1"], ["deploy", "greet"])


def test_only_running_launches_the_person_may_cancel_are_offered(routes: LaunchRoutes) -> None:
    run_id = routes.launch(SAM, None, {**BODY, "values": {"vars": {"pause": 1}}}).body["run"]
    assert routes.cancellable(SAM, "web", [run_id, "not-a-run"]) == {run_id}
    assert routes.cancellable(VIEWER, "web", [run_id]) == set()
    assert routes.cancellable(SAM, "", [run_id]) == {run_id}
    finished(routes, run_id)


def test_limits_cannot_read_files_or_look_like_options() -> None:
    from antsible.routes.launch import value_problem

    assert "may not start" in (value_problem("limit", "@/etc/hosts") or "")
    assert "may not start" in (value_problem("limit", "-x") or "")
    assert value_problem("limit", "web:&prod") is None
    # A NUL left a run queued for ever: it could never reach the command line.
    assert value_problem("limit", "web\u0000") is not None
    assert value_problem("limit", "web\tdb") is not None


def test_every_ansible_variable_needs_allowing() -> None:
    from antsible.running import refused_variables

    found = refused_variables({"ansible_paramiko_proxy_command": "x", "app": 1,
                               "ansible_user": "y"}, ("ansible_user",))
    assert found == ["ansible_paramiko_proxy_command"]


def test_a_limit_may_be_filled_from_the_survey_and_is_checked_again() -> None:
    from dataclasses import replace

    from antsible.config.model  import Project
    from antsible.routes.launch import fill_values
    project = Project("site", "Site", "", None, {}, "")
    base    = _template_for_filling()

    def filled(limit: str, answers: dict[str, Any]) -> Any:
        template = replace(base, limit=limit)
        values   = launch_values(template, None)
        assert isinstance(values, dict)
        return fill_values(values, template, project, answers, "pam:sam")

    assert filled("{{ survey.region }}_web", {"region": "eu"})["limit"] == "eu_web"
    assert "may not start with - or @" in filled("{{ survey.region }}", {"region": "@/etc/x"})
    assert "Nothing is called survey.regoin" in filled("{{ survey.regoin }}_web",
                                                        {"region": "eu"})
    assert "every host" in filled("{{ survey.region }}", {"region": ""})


def _template_for_filling() -> Any:
    from antsible.config.loader import load_config
    from pathlib                import Path as PathType
    import tempfile
    with tempfile.TemporaryDirectory() as folder:
        root = PathType(folder)
        write(root, "orgs/web/org.yml", "name: Web\n")
        write(root, "orgs/web/projects/site/project.yml",
              "name: Site\nrepository: { path: /srv }\n")
        write(root, "orgs/web/projects/site/templates/hello.yml", TEMPLATE)
        return load_config(root).organizations["web"].projects["site"].templates["hello"]


def test_inventories_and_credentials_may_be_chosen_at_launch(routes: LaunchRoutes,
                                                             tmp_path: Path) -> None:
    from antsible.routes.launch import chosen_template
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/credentials.yml", "credentials:\n  deploy: { kind: token }\n"
                                            "  other: { kind: token }\n")
    write(root, "orgs/web/inventories/lab/inventory.yml", "name: Lab\n")
    write(root, "orgs/web/inventories/lab/hosts/hosts.yml", "all:\n  hosts:\n    lab1: {}\n")
    write(root, "orgs/web/projects/site/templates/hello.yml",
          TEMPLATE.replace("ask: [limit, vars]", "ask: [limit, inventories, credentials]"))
    assert routes.orgs.watcher.check() and routes.orgs.watcher.config.problems == []
    organization = routes.orgs.watcher.config.organizations["web"]
    template = organization.projects["site"].templates["hello"]
    values = launch_values(template, {"inventories": ["lab"], "credentials": ["deploy"]})
    assert isinstance(values, dict)
    chosen = chosen_template(template, values)
    assert (chosen.inventories, chosen.inventory, chosen.credentials) == (("lab",), "", ("deploy",))
    # The template's own when nothing is chosen; a list of names, each once, and one inventory
    # at least.
    assert chosen_template(template, launch_values(template, None)) is template  # type: ignore[arg-type]
    assert "each once" in str(launch_values(template, {"credentials": ["deploy", "deploy"]}))
    from antsible.routes.launch import value_problem
    assert "at least one" in str(value_problem("inventories", []))
    # Each must be the organization's, and one the person may use (sam may run projects, and
    # was given nothing on inventories or credentials).
    assert "no inventory" in routes._chosen_problem(organization, SAM, template,
                                                    {"inventories": ["nope"]})
    assert "may not use the inventory" in routes._chosen_problem(organization, SAM, template,
                                                                 {"inventories": ["lab"]})
    assert "may not use the credential" in routes._chosen_problem(organization, SAM, template,
                                                                  {"credentials": ["other"]})


def test_relaunching_failed_hosts_runs_on_only_them(routes: LaunchRoutes,
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    import antsible.routes.launch as launch_routes
    first = routes.launch(SAM, None, {**BODY, "values": {"limit": "web3"}}).body["run"]
    finished(routes, first)
    monkeypatch.setattr(launch_routes, "failed_hosts", lambda _folder: [])
    nothing = routes.again(SAM, None, {"org": "web", "run": first, "failed": True})
    assert nothing.status == HTTPStatus.CONFLICT
    monkeypatch.setattr(launch_routes, "failed_hosts", lambda _folder: ["db1", "web2"])
    again = routes.again(SAM, None, {"org": "web", "run": first, "failed": True})
    assert again.status == HTTPStatus.ACCEPTED
    second = routes.runner.record("web", again.body["run"])
    assert second is not None and second.asked["limit"] == "db1,web2"
    # Never from a request: a body's own "only_hosts" is not a launch value.
    sneaky = routes.launch(SAM, None, {**BODY, "only_hosts": "all"})
    assert sneaky.status != HTTPStatus.ACCEPTED or \
        routes.runner.record("web", sneaky.body["run"]).asked["limit"] != "all"


def test_a_run_s_failed_hosts_come_from_its_final_totals(tmp_path: Path) -> None:
    import json as json_module
    from antsible.events import EVENTS_FILE
    from antsible.runs   import failed_hosts
    totals = {"web1": {"ok": 2}, "web2": {"failures": 1}, "db1": {"unreachable": 1}}
    lines  = [{"type": "run_start", "t": 1}, {"type": "stats", "totals": totals, "t": 2},
              {"type": "run_end", "outcome": "failed", "t": 3}]
    (tmp_path / EVENTS_FILE).write_text("".join(json_module.dumps(line) + "\n" for line in lines))
    assert failed_hosts(tmp_path) == ["db1", "web2"]
    assert failed_hosts(tmp_path / "gone") == []
