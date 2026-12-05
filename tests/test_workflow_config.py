"""Workflow files: steps, what they wait for, loops, references, and ``.d`` folders."""

# =============================================================================
# Imports
# =============================================================================

from pathlib import Path

import pytest

from antsible.config.loader    import load_config
from antsible.config.model     import Config
from antsible.config.workflows import after_of, fill_workflow

from test_config import write


# =============================================================================
# Constants
# =============================================================================

PROJECT  = "name: Site\nrepository: { path: /srv/site }\n"
TEMPLATE = """\
name: Deploy web
playbook: site.yml
inventory: inventory.ini
ask: [limit, vars]
survey:
  release: { type: text }
"""
WORKFLOW = """\
name: Release
survey:
  release: { label: Release, type: text, required: true }
steps:
  pull:
    sync: project
  web:
    run: Deploy web
    after: pull
    limit: web
    answers: { release: "{{ workflow.release }}" }
  smoke:
    run: deploy-web
    after: web
  rollback:
    run: site/Deploy web
    after: { web: failed, smoke: failed }
    join: any
"""


# =============================================================================
# Helpers
# =============================================================================

def load(tmp_path: Path, workflow: str, place: str = "workflows/release.yml") -> Config:
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", "name: Web\n")
    write(root, "orgs/web/projects/site/project.yml", PROJECT)
    write(root, "orgs/web/projects/site/templates/deploy-web.yml", TEMPLATE)
    write(root, f"orgs/web/projects/site/{place}", workflow)
    return load_config(root)


def messages(config: Config) -> list[str]:
    return [problem.message for problem in config.problems]


# =============================================================================
# Tests
# =============================================================================

def test_a_workflow_loads_with_its_steps(tmp_path: Path) -> None:
    config = load(tmp_path, WORKFLOW)
    assert messages(config) == []
    workflow = config.organizations["web"].projects["site"].workflows["release"]
    assert [step.name for step in workflow.steps] == ["pull", "web", "smoke", "rollback"]
    assert workflow.step("rollback").after == {"web": "failed", "smoke": "failed"}
    assert workflow.step("rollback").join == "any"
    assert workflow.step("pull").action == "sync"
    assert workflow.step("web").values == {"limit": "web"}


@pytest.mark.parametrize(("change", "message"), [
    (("after: pull\n    limit", "after: nowhere\n    limit"), "not another step"),
    (("    after: web\n", "    after: rollback\n"), "wait on each other"),
    (("run: deploy-web", "run: missing"), "not a template here"),
    (("limit: web", "check: true"), "does not let “check”"),
    (("{{ workflow.release }}", "{{ workflow.nope }}"), "not a question"),
    (("    sync: project\n", "    sync: project\n    run: deploy-web\n"), "one of “run”"),
    (("    sync: project\n", "    switch: workflow.release\n"), "needs “cases”"),
    (("    sync: project\n", "    switch: workflow.release ==\n    cases: [a]\n"),
     "cannot be read"),
    (("after: { web: failed, smoke: failed }", "after: { web: maybe }"), "not “maybe”"),
])
def test_workflow_mistakes_are_reported(tmp_path: Path, change: tuple[str, str],
                                        message: str) -> None:
    found = messages(load(tmp_path, WORKFLOW.replace(*change)))
    assert any(message in text for text in found), found


def test_a_workflow_can_be_a_folder_with_one_step_per_file(tmp_path: Path) -> None:
    root = tmp_path / "antsible.d"
    load(tmp_path, "name: Release\nsteps:\n  pull: { sync: project }\n",
         "workflows/release.d/workflow.yml")
    write(root, "orgs/web/projects/site/workflows/release.d/steps.d/web.yml",
          "run: deploy-web\nafter: pull\n")
    workflow = load_config(root).organizations["web"].projects["site"].workflows["release"]
    assert [step.name for step in workflow.steps] == ["pull", "web"]


def test_after_and_workflow_answers_are_read() -> None:
    assert after_of("a") == {"a": "succeeded"}
    assert after_of(["a", "b"]) == {"a": "succeeded", "b": "succeeded"}
    assert fill_workflow({"x": "{{ workflow.n }}", "y": "v{{ workflow.n }}"}, {"n": 3}) == \
        {"x": 3, "y": "v3"}


def test_layout_and_notes_are_kept_and_checked(tmp_path: Path) -> None:
    extra  = ("layout:\n  web: [120, 40]\n"
              "notes:\n  why: { text: Rolls back on any failure., at: [400, 0] }\n")
    config = load(tmp_path, WORKFLOW + extra)
    assert messages(config) == []
    workflow = config.organizations["web"].projects["site"].workflows["release"]
    assert workflow.layout == {"web": (120, 40)}
    assert workflow.notes[0].text == "Rolls back on any failure."
    assert workflow.notes[0].at == (400, 0)
    found = messages(load(tmp_path, WORKFLOW + "layout:\n  nowhere: [1, 2]\n"))
    assert any("no step “nowhere”" in text for text in found)


def test_a_step_passes_a_password_only_from_the_workflow_and_names_real_presets(
        tmp_path: Path) -> None:
    root = tmp_path / "antsible.d"
    load(tmp_path, WORKFLOW)
    write(root, "orgs/web/projects/site/templates/deploy-web.yml", TEMPLATE
          + "  token: { type: password }\n"
          + "presets:\n  canary: { label: Canary, limit: web1 }\n")
    step = ("name: Secret\nsurvey:\n  token: {{ type: password }}\nsteps:\n  web:\n"
            "    run: deploy-web\n    preset: {preset}\n    answers: {{ token: {token} }}\n")
    passed = step.format(preset="canary", token='"{{ workflow.token }}"')
    write(root, "orgs/web/projects/site/workflows/release.yml", passed)
    config = load_config(root)
    assert messages(config) == []
    workflow = config.organizations["web"].projects["site"].workflows["release"]
    assert workflow.steps[0].preset == "canary"
    write(root, "orgs/web/projects/site/workflows/release.yml",
          step.format(preset="nope", token="hunter22"))
    found = messages(load_config(root))
    assert any("has no preset “nope”" in message for message in found)
    assert any("never written in a file" in message for message in found)


def test_a_step_runs_another_workflow_never_in_a_loop(tmp_path: Path) -> None:
    outer = ("name: Outer\nsteps:\n  inner:\n    workflow: release\n"
             "    answers: { release: v2 }\n")
    config = load(tmp_path, outer, "workflows/outer.yml")
    write(tmp_path / "antsible.d", "orgs/web/projects/site/workflows/release.yml", WORKFLOW)
    config = load_config(tmp_path / "antsible.d")
    assert messages(config) == []
    step = config.organizations["web"].projects["site"].workflows["outer"].steps[0]
    assert (step.action, step.target, step.answers) == ("workflow", "release", {"release": "v2"})
    # A workflow that is not there, an answer it does not ask, launch values it cannot take.
    missing = load(tmp_path, "name: Lost\nsteps:\n  inner: { workflow: nowhere }\n",
                   "workflows/lost.yml")
    assert any("not a workflow here" in message for message in messages(missing))
    wrong = load(tmp_path, "name: Odd\nsteps:\n  inner: { workflow: outer, answers: { x: 1 } }\n",
                 "workflows/odd.yml")
    assert any("Outer has no question “x”" in message for message in messages(wrong))
    values = load(tmp_path, "name: Odd\nsteps:\n  inner: { workflow: outer, limit: web }\n",
                  "workflows/odd.yml")
    assert any("launch values" in message for message in messages(values))
    # Two workflows that run each other.
    looped = load(tmp_path, "name: Back\nsteps:\n  again: { workflow: outer }\n",
                  "workflows/back.yml")
    write(tmp_path / "antsible.d", "orgs/web/projects/site/workflows/outer.yml",
          "name: Outer\nsteps:\n  inner: { workflow: back }\n")
    looped = load_config(tmp_path / "antsible.d")
    assert any("run each other in a loop" in message for message in messages(looped))


def test_one_launch_never_fans_out_into_too_many_workflow_runs(tmp_path: Path) -> None:
    root = tmp_path / "antsible.d"
    load(tmp_path, "name: Leaf\nsteps:\n  a: { sync: project }\n", "workflows/leaf.yml")
    eight = "".join(f"  s{index}: {{ workflow: leaf }}\n" for index in range(8))
    write(root, "orgs/web/projects/site/workflows/mid.yml", f"name: Mid\nsteps:\n{eight}")
    middles = eight.replace("leaf", "mid")
    write(root, "orgs/web/projects/site/workflows/top.yml", f"name: Top\nsteps:\n{middles}")
    found = messages(load_config(root))
    # Top starts 8 Mids, each 8 Leafs: 73 runs in all.
    assert any("would start 73 workflow runs" in message for message in found)
    assert not any("Mid" in message and "would start" in message for message in found)
