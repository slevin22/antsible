"""Schedule files: what they run, when, and what they run it with."""

# =============================================================================
# Imports
# =============================================================================

from pathlib import Path

import pytest

from ansible_log_viewer.config.loader import load_config
from ansible_log_viewer.config.model  import Config

from test_config import write


# =============================================================================
# Constants
# =============================================================================

TEMPLATE = """\
name: Patch
playbook: site.yml
inventory: inventory.ini
ask: [limit]
survey:
  release: { type: choice, options: [v1, v2] }
"""

WORKFLOW = "name: Release\nsteps:\n  one: { run: patch }\n"

NIGHTLY = """\
name: Nightly patch
run: Patch
every: weekday at 02:00
timezone: Europe/London
if_running: queue
limit: web
answers: { release: v2 }
"""


# =============================================================================
# Helpers
# =============================================================================

def load(tmp_path: Path, schedule: str, place: str = "schedules/nightly.yml") -> Config:
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", "name: Web\n")
    write(root, "orgs/web/projects/site/project.yml", "name: Site\nrepository: { path: /srv }\n")
    write(root, "orgs/web/projects/site/templates/patch.yml", TEMPLATE)
    write(root, "orgs/web/projects/site/workflows/release.yml", WORKFLOW)
    write(root, f"orgs/web/projects/site/{place}", schedule)
    return load_config(root)


def messages(config: Config) -> list[str]:
    return [problem.message for problem in config.problems]


# =============================================================================
# Tests
# =============================================================================

def test_a_schedule_loads(tmp_path: Path) -> None:
    config = load(tmp_path, NIGHTLY, "schedules/Nightly/nightly.yml")
    assert messages(config) == []
    schedule = config.organizations["web"].projects["site"].schedules["nightly"]
    assert (schedule.kind, schedule.target, schedule.rule, schedule.timezone) == \
        ("template", "Patch", "weekday at 02:00", "Europe/London")
    assert schedule.if_running == "queue" and schedule.values == {"limit": "web"}
    assert schedule.group == ("Nightly",) and not schedule.paused


def test_a_schedule_can_run_a_workflow_by_cron(tmp_path: Path) -> None:
    config = load(tmp_path, "name: Weekly\nworkflow: release\ncron: 0 3 * * 0\n")
    assert messages(config) == []
    schedule = config.organizations["web"].projects["site"].schedules["nightly"]
    assert schedule.kind == "workflow" and schedule.cron


@pytest.mark.parametrize(("change", "message"), [
    (("every: weekday at 02:00", "every: someday"), "Say when"),
    (("every: weekday at 02:00", "cron: 0 2 *"), "five fields"),
    (("timezone: Europe/London", "timezone: Mars/Base"), "not a timezone"),
    (("run: Patch", "run: Missing"), "not a template here"),
    (("limit: web", "check: true"), "does not let “check”"),
    (("release: v2", "release: v9"), "not one of the options"),
    (("run: Patch\n", "run: Patch\nworkflow: release\n"), "one of them"),
])
def test_schedule_mistakes_are_reported(tmp_path: Path, change: tuple[str, str],
                                        message: str) -> None:
    found = messages(load(tmp_path, NIGHTLY.replace(*change)))
    assert any(message in text for text in found), found


def test_the_organization_schedules_inventory_reads(tmp_path: Path) -> None:
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", "name: Web\n")
    write(root, "orgs/web/inventories/prod/inventory.yml", "name: Prod\n")
    write(root, "orgs/web/schedules/read-prod.yml",
          "name: Read prod\nread: prod\nevery: day at 05:00\n")
    config = load_config(root)
    assert messages(config) == []
    schedule = config.organizations["web"].schedules["read-prod"]
    assert (schedule.kind, schedule.target) == ("read", "prod")

    write(root, "orgs/web/schedules/read-gone.yml",
          "name: Gone\nread: gone\nevery: day at 05:00\n")
    write(root, "orgs/web/schedules/runs.yml",
          "name: Runs\nread: prod\nevery: day at 05:00\nlimit: web1\n")
    found = messages(load_config(root))
    assert any("“gone”, which is not an inventory" in message for message in found)
    assert any("takes no launch values" in message for message in found)


def test_a_project_schedule_cannot_read_an_inventory(tmp_path: Path) -> None:
    found = messages(load(tmp_path, "name: Read\nread: prod\nevery: day at 05:00\n"))
    assert any("lives in the organization's schedules/ folder" in message for message in found)
