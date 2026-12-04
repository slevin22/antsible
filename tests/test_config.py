"""Reading config files and organizations, without a server."""

# =============================================================================
# Imports
# =============================================================================

from pathlib import Path

import pytest

from antsible.access            import WHOLE_ORGANIZATION, can
from antsible.auth.identity     import Identity
from antsible.config.loader     import load_config
from antsible.config.model      import DEFAULT_ORG
from antsible.config.watcher    import ConfigWatcher
from antsible.config.yaml_lines import YamlProblem, read_yaml


# =============================================================================
# Constants
# =============================================================================

ORG = """\
name: Web team
members: [ldap:@web]
teams:
  web-ops: [pam:sam]
grants:
  - to: team:web-ops
    can: run
    on: project:Website
  - to: ldap:@web
    can: view
    on: all
"""

PROJECT = """\
name: Website
owner: team:web-ops
repository: { git: https://git.example.com/web.git, branch: main }
"""

STRAY = Identity("pam", "stray")


# =============================================================================
# Helpers
# =============================================================================

def write(root: Path, relative: str, text: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def config_root(tmp_path: Path) -> Path:
    write(tmp_path, "orgs/web-team/org.yml", ORG)
    write(tmp_path, "orgs/web-team/projects/website/project.yml", PROJECT)
    return tmp_path


def problems_of(root: Path) -> list[tuple[str, int, str]]:
    return [(problem.file, problem.line, problem.message) for problem in load_config(root).problems]


# =============================================================================
# Reading YAML
# =============================================================================

def test_yaml_booleans_are_only_true_and_false() -> None:
    value = read_yaml("a: on\nb: no\nc: yes\nd: true\ne: False\n").value
    assert value == {"a": "on", "b": "no", "c": "yes", "d": True, "e": False}


@pytest.mark.parametrize(("text", "words", "line"), [
    ("a: &x 1\nb: *x\n",           "Anchors",  1),
    ("base: {a: 1}\nb:\n  <<: {a: 2}\n", "Merge keys", 3),
    ("a: !!python/name:os.system x\n", "Tags",  1),
    ("a: 1\na: 2\n",               "given twice", 2),
    ("a: [1, 2\n",                 "not valid YAML", 2),
])
def test_yaml_refuses_what_config_never_needs(text: str, words: str, line: int) -> None:
    with pytest.raises(YamlProblem) as caught:
        read_yaml(text)
    assert words in caught.value.message
    assert caught.value.line == line


def test_yaml_remembers_lines() -> None:
    located = read_yaml("name: x\ngrants:\n  - to: pam:sam\n    can: view\n")
    assert located.line_of(("grants", 0, "can")) == 4
    assert located.line_of(("grants", 0, "missing")) == 3


# =============================================================================
# Loading
# =============================================================================

def test_a_clean_config_loads(config_root: Path) -> None:
    config = load_config(config_root)
    assert config.problems == []
    organization = config.organizations["web-team"]
    assert organization.name == "Web team"
    assert organization.projects["website"].repositories["main"]["branch"] == "main"


def test_problems_point_at_their_line_with_a_suggestion(config_root: Path) -> None:
    write(config_root, "orgs/web-team/org.yml",
          ORG + "  - to: team:webops\n    can: view\n    on: project:Websit\n")
    messages = problems_of(config_root)
    assert ("orgs/web-team/org.yml", 12,
            "There is no team “webops” in this organization. Did you mean “web-ops”?") in messages
    assert any("Did you mean “Website”" in message for _, _, message in messages)


def test_unknown_settings_are_refused(config_root: Path) -> None:
    write(config_root, "orgs/web-team/org.yml", ORG + "membrs: [pam:x]\n")
    [(_, line, message)] = problems_of(config_root)
    assert line == 12
    assert "Did you mean “members”" in message


def test_a_broken_organization_keeps_its_last_good_config(config_root: Path) -> None:
    good = load_config(config_root)
    write(config_root, "orgs/web-team/org.yml", "name: [\n")
    again = load_config(config_root, good)
    assert again.organizations["web-team"] is good.organizations["web-team"]
    assert again.problems


def test_one_broken_organization_never_stops_another(config_root: Path) -> None:
    write(config_root, "orgs/other/org.yml", "name: Other\ngrants: nope\n")
    config = load_config(config_root)
    assert "web-team" in config.organizations
    assert "other" not in config.organizations


def test_folder_names_must_be_safe(config_root: Path) -> None:
    write(config_root, "orgs/Bad Name/org.yml", "name: Bad\n")
    assert any("folder name" in message for _, _, message in problems_of(config_root))


def test_without_organizations_everyone_may_view_a_stand_in(tmp_path: Path) -> None:
    config = load_config(tmp_path)
    assert list(config.organizations) == [DEFAULT_ORG]
    assert can(config.organizations[DEFAULT_ORG], STRAY, "view", WHOLE_ORGANIZATION)
    assert not can(config.organizations[DEFAULT_ORG], STRAY, "run", WHOLE_ORGANIZATION)


def test_files_antsible_does_not_read_yet_are_listed(config_root: Path) -> None:
    write(config_root, "orgs/web-team/projects/website/inventories/production.yml",
          "name: Production\n")
    kinds = {file.path: file.kind for file in load_config(config_root).files}
    assert kinds["orgs/web-team/projects/website/inventories/production.yml"] == "not used yet"


def test_the_watcher_reloads_only_after_a_change(config_root: Path) -> None:
    seen: list[int] = []
    watcher = ConfigWatcher(config_root, lambda config, _: seen.append(len(config.organizations)))
    assert not watcher.check()
    write(config_root, "orgs/second/org.yml", "name: Second\n")
    assert watcher.check()
    assert seen == [1, 2]


def test_folder_names_may_have_underscores(tmp_path: Path) -> None:
    root = tmp_path / "antsible.d"
    write(root, "orgs/web_team/org.yml", "name: Web team\n")
    write(root, "orgs/web_team/projects/web_site/project.yml",
          "name: Web site\nrepository:\n  path: /srv\n")
    write(root, "orgs/web_team/projects/web_site/templates/deploy_web.yml",
          "name: Deploy web\nplaybook: site.yml\ninventory: inventory.ini\n")
    config = load_config(root)
    assert config.problems == []
    assert "deploy_web" in config.organizations["web_team"].projects["web_site"].templates


def test_a_template_with_no_inventory_asks_for_inventories(tmp_path: Path) -> None:
    write(tmp_path, "orgs/web/org.yml", "name: Web\n")
    write(tmp_path, "orgs/web/projects/site/project.yml",
          "name: Site\nrepository: { path: /srv }\n")
    write(tmp_path, "orgs/web/projects/site/templates/bare.yml",
          "name: Bare\nplaybook: site.yml\n")
    write(tmp_path, "orgs/web/projects/site/templates/named.yml",
          "name: Named\nplaybook: site.yml\ninventory: hosts.yml\nask: [limit]\n")
    templates = load_config(tmp_path).organizations["web"].projects["site"].templates
    assert templates["bare"].ask == ("inventories",)
    assert templates["named"].ask == ("limit",)
