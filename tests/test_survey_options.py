"""Survey options from a web address (through the checked fetcher, answers escaped, a token
only from the template's own credentials) and from a script in the project (run without secrets)."""

# =============================================================================
# Imports
# =============================================================================

import stat

from pathlib import Path
from typing  import Any

import pytest

from antsible                import survey_options
from antsible.activity       import ActivityLog
from antsible.config.watcher import ConfigWatcher
from antsible.fetcher        import Answer, FetchRefused
from antsible.routes.launch  import LaunchRoutes
from antsible.routes.orgs    import OrgRoutes
from antsible.projects       import ProjectFiles
from antsible.running        import Runner
from antsible.survey_options import SurveyOptions
from antsible.vault.store    import Vault

from test_config      import write
from test_routes_orgs import FakeAuth
from test_survey      import BODY, SAM, config_with


# =============================================================================
# Constants
# =============================================================================

TEMPLATE = """\
name: Deploy
playbook: site.yml
inventory: inventory.ini
survey:
  region: { type: choice, options: [eu, us/east] }
  site:
    type: choice
    options: { command: list-sites.sh, args: ["{{ answers.region }}"], key: sites }
  page:
    type: choice
    options: { url: "https://lists.example.com/pages?region={{ answers.region }}", key: items }
  secret_page:
    type: choice
    options: { url: "https://lists.example.com/secret", token: not-the-templates }
  broken:
    type: choice
    options: { command: fails.sh }
"""

SCRIPT = "#!/bin/sh\nprintf '{\"sites\": [\"%s-a\", \"%s-b\"]}' \"$1\" \"$1\"\n"


# =============================================================================
# Helpers
# =============================================================================

@pytest.fixture
def routes(tmp_path: Path) -> LaunchRoutes:
    site = tmp_path / "site"
    write(site, "site.yml", "- hosts: all\n  tasks: []\n")
    write(site, "inventory.ini", "web1\n")
    failing = "#!/bin/sh\necho nope >&2\nexit 3\n"
    for name, text in (("list-sites.sh", SCRIPT), ("fails.sh", failing)):
        write(site, name, text)
        (site / name).chmod((site / name).stat().st_mode | stat.S_IXUSR)
    assert config_with(tmp_path, TEMPLATE).problems == []
    watcher = ConfigWatcher(tmp_path / "antsible.d")
    auth: Any = FakeAuth()
    orgs   = OrgRoutes(watcher, ActivityLog(tmp_path / "state"), auth)
    files  = ProjectFiles(tmp_path / "state")
    runner = Runner(tmp_path / "runs", tmp_path / "state", Vault(tmp_path / "state", None),
                    files, lambda _: {})
    return LaunchRoutes(orgs, runner, SurveyOptions(runner, files, tmp_path / "state"))


def options(routes: LaunchRoutes, question: str, answers: dict[str, Any]) -> Any:
    return routes.survey_options(SAM, None, {**BODY, "question": question,
                                             "answers": answers}).body


# =============================================================================
# Tests
# =============================================================================

def test_a_script_in_the_project_gives_options(routes: LaunchRoutes) -> None:
    assert options(routes, "site", {"region": "eu"}) == {"options": ["eu-a", "eu-b"], "error": ""}
    failed = options(routes, "broken", {})
    assert failed["options"] == [] and "“fails.sh” failed: nope" in failed["error"]


def test_a_web_address_gives_options_with_answers_escaped(routes: LaunchRoutes,
                                                          monkeypatch: Any) -> None:
    asked: list[tuple[str, dict[str, str]]] = []

    def fake(url: str, **options: Any) -> Answer:
        asked.append((url, options["headers"]))
        return Answer(200, b'{"items": ["home", "about"]}')
    monkeypatch.setattr(survey_options, "fetch", fake)
    assert options(routes, "page", {"region": "us/east"}) == \
        {"options": ["home", "about"], "error": ""}
    assert asked[0][0] == "https://lists.example.com/pages?region=us%2Feast"
    assert "Authorization" not in asked[0][1]


def test_a_token_must_be_one_of_the_templates_credentials(routes: LaunchRoutes,
                                                          monkeypatch: Any) -> None:
    monkeypatch.setattr(survey_options, "fetch", lambda *_, **__: pytest.fail("fetched"))
    found = options(routes, "secret_page", {})
    assert found["options"] == [] and "not one of the template's credentials" in found["error"]


def test_a_refused_address_says_why(routes: LaunchRoutes, monkeypatch: Any) -> None:
    def refuse(*_: Any, **__: Any) -> Answer:
        raise FetchRefused("That address is inside this network.")
    monkeypatch.setattr(survey_options, "fetch", refuse)
    assert options(routes, "page", {"region": "eu"})["error"] == \
        "That address is inside this network."


@pytest.mark.parametrize("url", ["https://{{ answers.region }}/list",
                                 "https://lists.example.com{{ answers.region }}/list",
                                 "https://{{ answers.region }}.example.com/list"])
def test_an_answer_cannot_choose_the_host(tmp_path: Path, url: str) -> None:
    """A token credential is sent to the address, so the host is fixed in the template; answers may
    fill in only the path and query."""
    template = TEMPLATE.replace("https://lists.example.com/pages?region={{ answers.region }}", url)
    assert config_with(tmp_path, template).problems != []
