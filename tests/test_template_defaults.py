"""The server's template defaults (instance.yml, template_defaults): a template's own value wins,
then the server's default, then Antsible's own; and a changed default reaches every template that
follows it, its launch values and its runs."""

# =============================================================================
# Imports
# =============================================================================

from pathlib import Path

from antsible.config.loader    import load_config
from antsible.config.model     import Config, Template
from antsible.handoff          import Handoff
from antsible.routes.launch    import launch_values
from antsible.running.commands import command_for
from antsible.running.launches import Launch

from test_config import write


# =============================================================================
# Constants
# =============================================================================

PROJECT = "name: Site\nrepository: { path: /srv/site }\n"
FOLLOWS = "name: Show hosts\nplaybook: site.yml\ninventory: hosts.ini\n"
OWN     = ("name: Deploy\nplaybook: site.yml\ninventory: hosts.ini\nforks: 20\ncheck: false\n"
           "strategy: linear\n")


# =============================================================================
# Helpers
# =============================================================================

def load(root: Path, instance: str | None = None, previous: Config | None = None) -> Config:
    write(root, "orgs/web/org.yml", "name: Web\n")
    write(root, "orgs/web/projects/site/project.yml", PROJECT)
    write(root, "orgs/web/projects/site/templates/show-hosts.yml", FOLLOWS)
    write(root, "orgs/web/projects/site/templates/deploy.yml", OWN)
    if instance is not None:
        write(root, "instance.yml", instance)
    return load_config(root, previous)


def templates(config: Config) -> dict[str, Template]:
    return config.organizations["web"].projects["site"].templates


# =============================================================================
# Tests
# =============================================================================

def test_the_template_then_the_server_then_antsible_decides(tmp_path: Path) -> None:
    builtin = templates(load(tmp_path))
    assert builtin["show-hosts"].forks == 5 and builtin["show-hosts"].from_server == frozenset()
    assert builtin["show-hosts"].strategy == "" and builtin["show-hosts"].time_limit is None
    config = load(tmp_path, "template_defaults:\n  forks: 10\n  check: true\n"
                            "  strategy: free\n  time_limit: 60\n")
    assert config.problems == []
    follows, own = templates(config)["show-hosts"], templates(config)["deploy"]
    assert (follows.forks, follows.check, follows.strategy, follows.time_limit) == \
        (10, True, "free", 60)
    assert follows.from_server == {"forks", "check", "strategy", "time_limit"}
    assert follows.own == frozenset() and follows.verbosity == 0
    # A template's own value wins, even one that says what Antsible's default would.
    assert (own.forks, own.check, own.strategy) == (20, False, "linear")
    assert own.own == {"forks", "check", "strategy"} and own.from_server == {"time_limit"}


def test_a_template_without_forks_runs_with_the_server_default(tmp_path: Path) -> None:
    config  = load(tmp_path, "template_defaults: { forks: 12 }\n")
    project = config.organizations["web"].projects["site"]
    for slug, forks in (("show-hosts", "12"), ("deploy", "20")):
        template = project.templates[slug]
        launch   = Launch("web", project, template, "pam:sam", "", (), (), template.check,
                          template.diff, template.verbosity, {})
        command  = command_for(launch, Path("/srv/site"), Handoff())
        assert command[command.index("--forks") + 1] == forks


def test_a_changed_default_reaches_launch_values_once_the_config_reloads(tmp_path: Path) -> None:
    first = load(tmp_path, "template_defaults: { check: true, verbosity: 2 }\n")
    assert launch_values(templates(first)["show-hosts"], None)["check"] is True
    assert launch_values(templates(first)["show-hosts"], None)["verbosity"] == 2
    again = load(tmp_path, "template_defaults: { verbosity: 3 }\n", first)
    values = launch_values(templates(again)["show-hosts"], None)
    assert values["check"] is False and values["verbosity"] == 3
    assert launch_values(templates(again)["deploy"], None)["check"] is False


def test_a_default_the_server_would_refuse_is_a_problem(tmp_path: Path) -> None:
    found = [problem.message for problem in
             load(tmp_path, "template_defaults: { forks: 0, strategy: fast }\n").problems]
    assert len(found) >= 1


def test_a_template_may_say_no_time_limit_whatever_the_server_default(tmp_path: Path) -> None:
    write(tmp_path, "orgs/web/projects/site/templates/long.yml",
          "name: Long\nplaybook: site.yml\ninventory: hosts.ini\ntime_limit: none\n")
    config = load(tmp_path, "template_defaults:\n  time_limit: 60\n")
    assert config.problems == []
    long = templates(config)["long"]
    assert long.time_limit is None and "time_limit" in long.own
    assert "time_limit" not in long.from_server
    assert templates(config)["show-hosts"].time_limit == 60
    write(tmp_path, "orgs/web/projects/site/templates/long.yml",
          "name: Long\nplaybook: site.yml\ninventory: hosts.ini\ntime_limit: forever\n")
    refused = load_config(tmp_path)
    assert any("or none" in problem.message for problem in refused.problems)
