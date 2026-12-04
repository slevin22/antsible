"""Antsible's example config files: one of every kind, in ``antsible/examples/``.

They are laid out as ``antsible.d/`` is, with one organization called ``example``, and they load
without a problem (tests/test_examples.py checks). A server copies them into
``<config dir>/examples/`` on its first start, beside ``antsible.d/`` rather than in it, so
nothing in them is loaded; and the pages read them, to start a new file from one.
"""

# =============================================================================
# Imports
# =============================================================================

import logging
import shutil

from pathlib import Path

from antsible.config.modes import make_config_folder


# =============================================================================
# Constants
# =============================================================================

EXAMPLES_DIR = Path(__file__).resolve().parents[1] / "examples"
COPY_FOLDER  = "examples"
EXAMPLE_ORG  = "orgs/example"
EXAMPLE_SITE = f"{EXAMPLE_ORG}/projects/site"

# Each kind of file the pages may start from, and its example's path in EXAMPLES_DIR.
KINDS: dict[str, str] = {
    "instance"          : "instance.yml",
    "organization"      : f"{EXAMPLE_ORG}/org.yml",
    "credentials"       : f"{EXAMPLE_ORG}/credentials.yml",
    "credential"        : f"{EXAMPLE_ORG}/credentials.d/hook-token.yml",
    "credential-type"   : f"{EXAMPLE_ORG}/credential-types/example-cloud.yml",
    "library"           : f"{EXAMPLE_ORG}/library.yml",
    "environment"       : f"{EXAMPLE_ORG}/environments/web-tools.yml",
    "inventory"         : f"{EXAMPLE_ORG}/inventories/datacenter/inventory.yml",
    "inventory-source"  : f"{EXAMPLE_ORG}/inventories/from-project/inventory.yml",
    "inventory-filtered": f"{EXAMPLE_ORG}/inventories/production-web/inventory.yml",
    "inventory-combined": f"{EXAMPLE_ORG}/inventories/everything/inventory.yml",
    "inventory-sources" : f"{EXAMPLE_ORG}/inventories/several/inventory.yml",
    "hosts"             : f"{EXAMPLE_ORG}/inventories/datacenter/hosts/hosts.yml",
    "group-vars"        : f"{EXAMPLE_ORG}/inventories/datacenter/hosts/group_vars/web.yml",
    "inventory-plugin"  : f"{EXAMPLE_ORG}/inventories/datacenter/hosts/constructed.yml",
    "inventory-read"    : f"{EXAMPLE_ORG}/schedules/read-datacenter.yml",
    "project"           : f"{EXAMPLE_SITE}/project.yml",
    "template"          : f"{EXAMPLE_SITE}/templates/deploy-web.yml",
    "workflow"          : f"{EXAMPLE_SITE}/workflows/release.yml",
    "schedule"          : f"{EXAMPLE_SITE}/schedules/nightly-check.yml",
    "preferences"       : "preferences/local/pat.yml",
}

# The organization a new server starts with, so there is somewhere to put projects at once.
# Like the stand-in used when no organizations are configured, everyone who may sign in can
# view it; instance administrators may do anything in it.
DEFAULT_ORG_FILE = "orgs/default/org.yml"
DEFAULT_ORG_TEXT = """\
# The organization Antsible starts with. Add people and grants on its People page, and more
# organizations under Configurations, Instance; examples/orgs/example/org.yml, beside
# antsible.d/, shows every setting.
name: Default
members:
  - everyone
grants:
  - to: everyone
    can: view
    on: all
"""

LOGGER = logging.getLogger(__name__)


# =============================================================================
# Core Logic
# =============================================================================

def example_text(kind: str) -> str | None:
    """The text of the example of one kind, or ``None`` for a kind there is no example of."""
    path = KINDS.get(kind)
    return (EXAMPLES_DIR / path).read_text(encoding="utf-8") if path is not None else None


def copy_examples(config_dir: Path) -> bool:
    """Copy the examples into ``<config dir>/examples/`` when it is not there yet. A folder that
    is there is left exactly as it is, whatever someone did to it. Says whether it copied."""
    target = config_dir / COPY_FOLDER
    if target.exists() or target.is_symlink():
        return False
    try:
        shutil.copytree(EXAMPLES_DIR, target, ignore=shutil.ignore_patterns("__pycache__"))
    except OSError as error:
        # Not a reason to stop: the examples are a convenience, and the pages read their own.
        LOGGER.warning("The example config files could not be copied to %s: %s", target,
                       error.strerror or error)
        return False
    LOGGER.info("Example config files copied to %s", target)
    return True


def make_default_organization(config_root: Path) -> bool:
    """Make ``antsible.d/`` with one organization, ``default``, when there is no ``antsible.d/``
    yet: a first start. A folder that is there is left alone, even with no organizations in
    it, since someone made it that way. Says whether it made one."""
    if config_root.exists() or config_root.is_symlink():
        return False
    target = config_root / DEFAULT_ORG_FILE
    try:
        make_config_folder(target.parent, exist_ok=False)
        target.write_text(DEFAULT_ORG_TEXT, encoding="utf-8")
    except OSError as error:
        # Not a reason to stop: without it the pages work in the stand-in organization.
        LOGGER.warning("The default organization could not be made in %s: %s", config_root,
                       error.strerror or error)
        return False
    LOGGER.info("Made the organization default in %s", config_root)
    return True
