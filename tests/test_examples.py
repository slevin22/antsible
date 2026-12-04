"""Antsible's example config files load cleanly, show every setting, write lists as lists, and
reach a server's config folder and its pages."""

# =============================================================================
# Imports
# =============================================================================

import re
import shutil

from pathlib import Path

import pytest

from antsible.config.examples   import (EXAMPLES_DIR, KINDS, copy_examples,
                                       make_default_organization)
from antsible.config.kinds      import (CREDENTIAL, CREDENTIAL_TYPE_FILE, CREDENTIALS_FILE,
                                        ENVIRONMENT_FILE, INSTANCE_FILE, INVENTORY_FILE,
                                        LIBRARY_FILE, ORGANIZATION_FILE, PROJECT_FILE)
from antsible.config.loader     import load_config
from antsible.config.schedules  import SCHEDULE_FILE
from antsible.config.schema     import ListOf, MapOf, OneOf, Record, Spec
from antsible.config.survey     import SOURCES, TEMPLATE_FILE
from antsible.config.workflows  import WORKFLOW_FILE
from antsible.config.yaml_lines import read_yaml
from antsible.routes.examples   import ExampleRoutes


# =============================================================================
# Constants
# =============================================================================

ORG  = "orgs/example"
SITE = f"{ORG}/projects/site"

# Each kind of file, and the examples that between them must show every setting it takes.
SPECS: dict[str, tuple[Record, tuple[str, ...]]] = {
    "instance"       : (INSTANCE_FILE, ("instance.yml",)),
    "organization"   : (ORGANIZATION_FILE, (f"{ORG}/org.yml",)),
    "credentials"    : (CREDENTIALS_FILE, (f"{ORG}/credentials.yml",)),
    "credential"     : (CREDENTIAL, (f"{ORG}/credentials.d/hook-token.yml",)),
    "credential type": (CREDENTIAL_TYPE_FILE, (f"{ORG}/credential-types/example-cloud.yml",)),
    "library"        : (LIBRARY_FILE, (f"{ORG}/library.yml",)),
    "environment"    : (ENVIRONMENT_FILE, (f"{ORG}/environments/web-tools.yml",)),
    "inventory"      : (INVENTORY_FILE, tuple(f"{ORG}/inventories/{name}/inventory.yml" for name
                                              in ("datacenter", "from-project", "production-web",
                                                  "everything", "several"))),
    "project"        : (PROJECT_FILE, (f"{SITE}/project.yml",)),
    "template"       : (TEMPLATE_FILE, (f"{SITE}/templates/deploy-web.yml",)),
    "workflow"       : (WORKFLOW_FILE, (f"{SITE}/workflows/release.yml",)),
    "schedule"       : (SCHEDULE_FILE, (f"{SITE}/schedules/nightly-check.yml",
                                        f"{ORG}/schedules/read-datacenter.yml")),
}

# A list or mapping written in flow style ([a, b] or { a: 1 }), set or commented out. {} (an
# empty mapping, as Ansible's inventories write "nothing more") and {{ }} are allowed.
FLOW = re.compile(r"[:-]\s+(?:\[|\{(?![{}]))")


# =============================================================================
# Helpers
# =============================================================================

def settings_in(spec: Spec) -> set[str]:
    """Every setting name a spec takes, at any depth, leaving out names people choose."""
    if isinstance(spec, Record):
        return set(spec.fields).union(*(settings_in(item) for item in spec.fields.values()))
    if isinstance(spec, ListOf):
        return settings_in(spec.item)
    if isinstance(spec, MapOf):
        return settings_in(spec.value)
    if isinstance(spec, OneOf):
        return set().union(*(settings_in(item) for item in spec.options))
    if type(spec).__name__ == "Options":
        return set().union(*(settings_in(source) for source in SOURCES.values()))
    return set()


def example_files() -> list[Path]:
    return sorted(path for path in EXAMPLES_DIR.rglob("*.yml"))


# =============================================================================
# Tests
# =============================================================================

def test_the_examples_load_without_a_problem(tmp_path: Path) -> None:
    root = tmp_path / "antsible.d"
    shutil.copytree(EXAMPLES_DIR, root)
    config = load_config(root)
    assert [f"{found.file}:{found.line}: {found.message}" for found in config.problems] == []
    example = config.organizations["example"]
    assert set(example.inventories) == {"datacenter", "from-project", "production-web",
                                        "everything", "several"}
    assert set(example.projects["site"].templates) == {"deploy-web"}
    assert set(example.projects["site"].workflows) == {"release"}
    assert set(example.schedules) == {"read-datacenter"}
    assert set(example.projects["site"].schedules) == {"nightly-check"}
    assert {file.kind for file in config.files} >= {
        "instance", "organization", "credentials", "credential", "credential type", "library",
        "environment", "inventory", "inventory file", "project", "template", "workflow",
        "schedule"}


@pytest.mark.parametrize("kind", SPECS)
def test_every_setting_is_shown_set_or_commented_out(kind: str) -> None:
    spec, paths = SPECS[kind]
    text    = "\n".join((EXAMPLES_DIR / path).read_text(encoding="utf-8") for path in paths)
    names   = settings_in(spec)
    if kind == "workflow":
        # A workflow's survey takes a fixed list of options for now, so no option sources.
        names -= set().union(*(settings_in(source) for source in SOURCES.values())) - {"limit"}
    missing = sorted(name for name in names
                     if not re.search(rf"^[ \t]*(?:#[ \t]*)?(?:-[ \t]+)?{re.escape(name)}:",
                                      text, re.MULTILINE))
    assert missing == []


def test_examples_write_lists_one_item_a_line() -> None:
    flow = [f"{path.relative_to(EXAMPLES_DIR)}: {line.strip()}" for path in example_files()
            for line in path.read_text(encoding="utf-8").splitlines()
            if FLOW.search(line.split(" # ")[0])]
    assert flow == []


def test_every_example_file_is_yaml_and_every_kind_has_one() -> None:
    for path in example_files():
        read_yaml(path.read_text(encoding="utf-8"))
    assert {EXAMPLES_DIR / path for path in KINDS.values()} <= set(example_files())


def test_a_first_start_copies_the_examples_and_later_ones_leave_them(tmp_path: Path) -> None:
    assert copy_examples(tmp_path)
    copied = tmp_path / "examples"
    assert (copied / KINDS["template"]).read_text() == \
        (EXAMPLES_DIR / KINDS["template"]).read_text()
    (copied / "instance.yml").write_text("name: Mine\n")
    (copied / KINDS["workflow"]).unlink()
    assert not copy_examples(tmp_path)
    assert (copied / "instance.yml").read_text() == "name: Mine\n"
    assert not (copied / KINDS["workflow"]).exists()
    # Outside antsible.d, so nothing in it is loaded.
    assert load_config(tmp_path / "antsible.d").problems == []


def test_a_first_start_makes_a_real_default_organization(tmp_path: Path) -> None:
    root = tmp_path / "antsible.d"
    assert make_default_organization(root)
    config = load_config(root)
    assert config.problems == []
    default = config.organizations["default"]
    assert default.name == "Default" and not default.is_stand_in
    # Opened to the antsible group, whatever the service's umask.
    assert (root / "orgs/default").stat().st_mode & 0o777 == 0o750
    assert not make_default_organization(root)
    # A folder someone emptied stays empty: the stand-in covers it.
    shutil.rmtree(root / "orgs")
    assert not make_default_organization(root)
    assert not (root / "orgs").exists()


def test_pages_read_each_example_by_kind() -> None:
    routes = ExampleRoutes()
    reply  = routes.example(None, "workflow")
    assert reply.body["path"] == KINDS["workflow"]
    assert reply.body["text"] == (EXAMPLES_DIR / KINDS["workflow"]).read_text(encoding="utf-8")
    assert set(routes.example(None, "").body["kinds"]) == set(KINDS)
    assert routes.example(None, "nothing").status == 404
