"""A template or workflow can insist on a limit, so nothing runs on every host by slip."""

# =============================================================================
# Imports
# =============================================================================

from pathlib import Path

from antsible.config.loader import load_config

from test_config import write


# =============================================================================
# Tests
# =============================================================================

def organization(tmp_path: Path, template: str, workflow: str = "") -> tuple[list[str], dict]:
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", "name: Web\n")
    write(root, "orgs/web/projects/site/project.yml", "name: Site\nrepository: { path: /srv }\n")
    write(root, "orgs/web/projects/site/templates/deploy.yml",
          f"name: Deploy\nplaybook: site.yml\ninventory: hosts.ini\n{template}")
    if workflow:
        write(root, "orgs/web/projects/site/workflows/release.yml", workflow)
    config = load_config(root)
    found = config.organizations.get("web")
    return [problem.message for problem in config.problems], found.projects if found else {}


def test_a_template_may_require_a_limit_it_has_or_asks_for(tmp_path: Path) -> None:
    problems, projects = organization(tmp_path, "require_limit: true\nlimit: web\n")
    assert problems == [] and projects["site"].templates["deploy"].require_limit
    problems, _ = organization(tmp_path / "asked", "require_limit: true\nask: [limit]\n")
    assert problems == []
    problems, _ = organization(tmp_path / "none", "require_limit: true\n")
    assert len(problems) == 1 and "needs a limit" in problems[0]
    problems, projects = organization(tmp_path / "off", "")
    assert problems == [] and not projects["site"].templates["deploy"].require_limit


def test_a_workflow_may_require_a_limit_on_every_step(tmp_path: Path) -> None:
    problems, projects = organization(
        tmp_path, "", "name: Release\nrequire_limit: true\nsteps:\n  go: { run: deploy }\n")
    assert problems == [] and projects["site"].workflows["release"].require_limit
