"""``.d`` folders: templates and credentials split into one file per piece, and shared pieces."""

# =============================================================================
# Imports
# =============================================================================

from pathlib import Path

from antsible.config.loader import load_config
from antsible.config.model  import Config

from test_config import write


# =============================================================================
# Constants
# =============================================================================

PROJECT  = "name: Site\nrepository: { path: /srv/site }\n"
BASE     = "name: Deploy\nplaybook: site.yml\ninventory: inventory.ini\n"
TEMPLATE = "orgs/web/projects/site/templates/deploy.d"
TICKET   = "label: Change ticket\ntype: text\npattern: 'CHG[0-9]{6}'\n"


# =============================================================================
# Helpers
# =============================================================================

def setup(tmp_path: Path) -> Path:
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", "name: Web\n")
    write(root, "orgs/web/projects/site/project.yml", PROJECT)
    write(root, f"{TEMPLATE}/template.yml", BASE)
    write(root, f"{TEMPLATE}/survey.d/10-environment.yml",
          "type: choice\noptions: [staging, production]\n")
    write(root, "orgs/web/shared/questions/ticket.yml", TICKET)
    link = root / TEMPLATE / "survey.d" / "20-ticket.yml"
    link.symlink_to(root / "orgs/web/shared/questions/ticket.yml")
    write(root, f"{TEMPLATE}/presets.d/hotfix.yml",
          "label: Hotfix\nanswers: { environment: staging, ticket: CHG000001 }\n")
    return root


def problems(config: Config) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for problem in config.problems:
        found.setdefault(problem.file, []).append(problem.message)
    return found


# =============================================================================
# Tests
# =============================================================================

def test_a_template_folder_gathers_its_pieces_in_order(tmp_path: Path) -> None:
    config = load_config(setup(tmp_path))
    assert config.problems == []
    template = config.organizations["web"].projects["site"].templates["deploy"]
    assert [question.name for question in template.survey] == ["environment", "ticket"]
    assert template.question("ticket").label == "Change ticket"
    assert template.presets["hotfix"].answers["ticket"] == "CHG000001"
    kinds = {file.path: file.kind for file in config.files}
    assert kinds["orgs/web/shared/questions/ticket.yml"] == "shared piece"
    assert kinds[f"{TEMPLATE}/survey.d/20-ticket.yml"] == "question"


def test_a_shared_piece_changes_every_template_that_links_it(tmp_path: Path) -> None:
    root = setup(tmp_path)
    write(root, "orgs/web/shared/questions/ticket.yml", TICKET.replace("Change ticket", "Ticket"))
    template = load_config(root).organizations["web"].projects["site"].templates["deploy"]
    assert template.question("ticket").label == "Ticket"


def test_problems_are_shown_in_the_piece_they_come_from(tmp_path: Path) -> None:
    root = setup(tmp_path)
    write(root, f"{TEMPLATE}/presets.d/hotfix.yml",
          "label: Hotfix\nanswers: { environment: qa }\n")
    found = problems(load_config(root))
    assert any("not one of the options" in message
               for message in found[f"{TEMPLATE}/presets.d/hotfix.yml"])


def test_a_piece_may_not_repeat_what_the_template_file_says(tmp_path: Path) -> None:
    root = setup(tmp_path)
    write(root, f"{TEMPLATE}/template.yml", BASE + "survey:\n  environment: { type: text }\n")
    found = problems(load_config(root))
    assert any("also in" in message for message in found[f"{TEMPLATE}/survey.d/10-environment.yml"])


def test_a_template_lives_in_one_place(tmp_path: Path) -> None:
    root = setup(tmp_path)
    write(root, "orgs/web/projects/site/templates/deploy.yml", BASE)
    assert "web" not in load_config(root).organizations


def test_pieces_linking_outside_the_config_are_ignored(tmp_path: Path) -> None:
    root    = setup(tmp_path)
    outside = tmp_path / "elsewhere.yml"
    outside.write_text("type: text\n")
    (root / TEMPLATE / "survey.d" / "30-sneaky.yml").symlink_to(outside)
    template = load_config(root).organizations["web"].projects["site"].templates["deploy"]
    assert template.question("sneaky") is None


def test_credentials_can_be_one_per_file(tmp_path: Path) -> None:
    root = setup(tmp_path)
    write(root, "orgs/web/credentials.yml", "credentials:\n  deploy: { kind: ssh }\n")
    write(root, "orgs/web/credentials.d/database.yml",
          "kind: password\ndescription: The database\n")
    credentials = load_config(root).organizations["web"].credentials
    assert sorted(credentials) == ["database", "deploy"]
    assert credentials["database"].file == "orgs/web/credentials.d/database.yml"
    write(root, "orgs/web/credentials.d/deploy.yml", "kind: ssh\n")
    found = problems(load_config(root))
    assert any("also in credentials.yml" in message
               for message in found["orgs/web/credentials.d/deploy.yml"])


def test_folders_are_groups_and_links_list_a_template_twice(tmp_path: Path) -> None:
    root = setup(tmp_path)
    write(root, "orgs/web/projects/site/templates/Deploys/Web/release.yml", BASE)
    (root / "orgs/web/projects/site/templates/Favourites").mkdir()
    (root / "orgs/web/projects/site/templates/Favourites/release.yml").symlink_to(
        root / "orgs/web/projects/site/templates/Deploys/Web/release.yml")
    config = load_config(root)
    assert config.problems == []
    release = config.organizations["web"].projects["site"].templates["release"]
    assert release.group == ("Deploys", "Web")
    assert release.also_in == (("Favourites",),)


def test_names_are_unique_across_groups_and_group_lines_are_refused(tmp_path: Path) -> None:
    root = setup(tmp_path)
    write(root, "orgs/web/projects/site/templates/One/release.yml", BASE)
    write(root, "orgs/web/projects/site/templates/Two/release.yml", BASE)
    found = problems(load_config(root))
    two   = found["orgs/web/projects/site/templates/Two/release.yml"]
    assert any("also called" in message for message in two)
    write(root, "orgs/web/projects/site/templates/Two/release.yml", BASE + "group: Two\n")
    write(root, "orgs/web/projects/site/templates/Two/other.yml", BASE + "group: Two\n")
    found = problems(load_config(root))
    assert any("Groups are folders" in message
               for message in found["orgs/web/projects/site/templates/Two/other.yml"])
