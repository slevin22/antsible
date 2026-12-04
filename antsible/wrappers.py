"""The antsible-* commands: Ansible's own commands, with Antsible's features. Each takes exactly
the arguments its Ansible command takes (``antsible-playbook site.yml -l web``) and runs that
command with Antsible's callback (an ordered log, secrets masked, the run recorded where the
Runs page can show it) and its lookups. Short forms: ``ants-playbook`` and so on (``ants``,
never ``ant``, whose commands are Apache Ant's).

The server's runs are given the same setup (``antsible_environment``), so a run behaves the
same whether a person starts it here or Antsible does.

Settings, from the environment:

``ANTSIBLE_RUN_DIR``       where runs are recorded (the server's ``--run-dir`` to show them
                           on its Runs page). By default the installed server's shared
                           /var/lib/antsible-runs, for members of the antsible group, or
                           else ~/.local/share/antsible/runs, which no server reads
``ANTSIBLE_ORGANIZATION``  the organization a run belongs to (its folder name)
``ANTSIBLE_PROJECT``       the project a run belongs to (its folder name)
``ANTSIBLE_CONFIG_DIR``    the server's configuration, for ``antsible:`` inventories
                           (by default /etc/antsible)
``ANTSIBLE_STATE_DIR``     the server's state, where Git projects' files are
                           (by default /var/lib/antsible)

An inventory given as ``antsible:<name>`` or ``antsible:<organization>/<name>`` (``-i
antsible:production``) is one of Antsible's named inventories: it is read from its sources as
the server's runs read them (its files, project files, other inventories, filters and rules),
and the run is filed under its organization unless ANTSIBLE_ORGANIZATION says otherwise.
"""

# =============================================================================
# Imports
# =============================================================================

import os
import shutil
import subprocess
import sys
import tempfile

from pathlib import Path


# =============================================================================
# Constants
# =============================================================================

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
PLUGIN_DIR   = Path(__file__).resolve().parent / "callback_plugins"
LOOKUP_DIR   = Path(__file__).resolve().parent / "lookup_plugins"
DEFAULT_RUNS = "~/.local/share/antsible/runs"
# Where an installed server keeps runs, which the antsible group may add to.
SHARED_RUNS  = "/var/lib/antsible-runs"
# Antsible's named inventories, given to -i as antsible:<name> or antsible:<org>/<name>.
INVENTORY_PREFIX = "antsible:"
DEFAULT_CONFIG   = "/etc/antsible"
DEFAULT_STATE    = "/var/lib/antsible"
CONFIG_FOLDER    = "antsible.d"
INVENTORY_FLAGS  = ("-i", "--inventory", "--inventory-file")
CALLBACK     = "antsible"

# Each Antsible command and the Ansible command it runs.
TOOLS = {
    "antsible"          : "ansible",
    "antsible-playbook" : "ansible-playbook",
    "antsible-inventory": "ansible-inventory",
    "antsible-galaxy"   : "ansible-galaxy",
    "antsible-vault"    : "ansible-vault",
    "antsible-config"   : "ansible-config",
    "antsible-doc"      : "ansible-doc",
    "antsible-pull"     : "ansible-pull",
    "antsible-console"  : "ansible-console",
}

# The commands that run tasks, so are recorded.
RECORDED = frozenset({"ansible", "ansible-playbook", "ansible-pull", "ansible-console"})


# =============================================================================
# Core logic
# =============================================================================

def antsible_environment(tool: str, run_dir: str | Path) -> dict[str, str]:
    """What an Ansible command needs for Antsible's features: its plugins, its callback for a
    command that runs tasks, and where runs are recorded."""
    found = {
        "PYTHONPATH"            : str(PACKAGE_ROOT),
        "ANSIBLE_LOOKUP_PLUGINS": str(LOOKUP_DIR),
    }
    if tool in RECORDED:
        found |= {
            "ANSIBLE_CALLBACK_PLUGINS"   : str(PLUGIN_DIR),
            "ANSIBLE_CALLBACKS_ENABLED"  : CALLBACK,
            # The ad hoc command loads callbacks only when asked to.
            "ANSIBLE_LOAD_CALLBACK_PLUGINS": "True",
            "ANTSIBLE_RUN_DIR"           : str(run_dir),
            "ANSIBLE_INJECT_INVOCATION"  : "True",
            "ANSIBLE_RETRY_FILES_ENABLED": "False",
        }
    return found


def _joined(name: str, ours: str, theirs: str | None) -> str:
    """A path or list setting with Antsible's part first and the person's own kept after it."""
    if not theirs:
        return ours
    separator = "," if name == "ANSIBLE_CALLBACKS_ENABLED" else os.pathsep
    parts = [ours, *(item for item in theirs.split(separator) if item and item != ours)]
    return separator.join(parts)


def command_environment(tool: str, environ: dict[str, str] | None = None) -> dict[str, str]:
    """The person's environment with Antsible's setup added, keeping their own plugin paths and
    callbacks too."""
    base = dict(os.environ if environ is None else environ)
    runs = os.path.expanduser(base.get("ANTSIBLE_RUN_DIR") or default_runs())
    for name, value in antsible_environment(tool, runs).items():
        joins = name in ("PYTHONPATH", "ANSIBLE_LOOKUP_PLUGINS", "ANSIBLE_CALLBACK_PLUGINS",
                         "ANSIBLE_CALLBACKS_ENABLED")
        base[name] = _joined(name, value, base.get(name)) if joins else value
    return base


def default_runs(shared: str = SHARED_RUNS) -> str:
    """Where runs are recorded when ANTSIBLE_RUN_DIR is not set: the installed server's shared
    folder when this person may add to it (the antsible group), so they show on its Runs page;
    else their own folder."""
    if os.path.isdir(shared) and os.access(shared, os.W_OK | os.X_OK):
        return shared
    return DEFAULT_RUNS


class NotAnInventory(Exception):
    """An antsible: inventory that cannot be used here; the message says why."""


def inventory_arguments(arguments: list[str]) -> list[tuple[int, str]]:
    """Each antsible: inventory among a command's arguments: (where its value is, the value
    after the prefix). -i NAME, -iNAME, --inventory NAME and --inventory=NAME."""
    found = []
    for index, argument in enumerate(arguments):
        value = None
        if argument in INVENTORY_FLAGS and index + 1 < len(arguments):
            value, at = arguments[index + 1], index + 1
        elif argument.startswith("--inventory="):
            value, at = argument.split("=", 1)[1], index
        elif argument.startswith("-i") and len(argument) > 2 and not argument.startswith("--"):
            value, at = argument[2:], index
        if value is not None and value.startswith(INVENTORY_PREFIX):
            found.append((at, value[len(INVENTORY_PREFIX):]))
    return found


def _organization_for(config: object, named: str, environ: dict[str, str]) -> tuple[str, str]:
    """(organization, inventory) for ``named``: org/name, or a name in ANTSIBLE_ORGANIZATION's
    organization, the default organization, or the only one."""
    organizations = getattr(config, "organizations", {})
    if "/" in named:
        organization, name = named.split("/", 1)
        return organization, name
    wanted = environ.get("ANTSIBLE_ORGANIZATION", "")
    if wanted:
        return wanted, named
    holding = [slug for slug, found in organizations.items() if named in found.inventories]
    if len(holding) == 1:
        return holding[0], named
    default = getattr(getattr(config, "instance", None), "default_organization", "")
    if default in holding:
        return default, named
    if holding:
        raise NotAnInventory(f"Several organizations have an inventory “{named}” "
                             f"({', '.join(sorted(holding))}): say which, as "
                             f"antsible:<org>/{named}.")
    raise NotAnInventory(f"There is no inventory “{named}” in Antsible's configuration.")


def resolve_inventories(arguments: list[str], environ: dict[str, str],
                        private: Path) -> tuple[list[str], str]:
    """The arguments with each antsible: inventory replaced by its sources' paths (written
    into ``private`` where they need writing), and the organization the run belongs to (or
    ""). Raises NotAnInventory with why one cannot be used."""
    found = inventory_arguments(arguments)
    if not found:
        return arguments, ""
    # Only now: plain Ansible commands never load Antsible's configuration.
    from antsible.config.loader import load_config
    from antsible.inventories   import InventoryFailed, InventoryPaths
    from antsible.projects      import ProjectFiles
    root = Path(environ.get("ANTSIBLE_CONFIG_DIR", DEFAULT_CONFIG)) / CONFIG_FOLDER
    if not os.access(root, os.R_OK | os.X_OK):
        raise NotAnInventory(f"Antsible's configuration ({root}) cannot be read here: join the "
                             "antsible group, or set ANTSIBLE_CONFIG_DIR.")
    config = load_config(root)
    paths  = InventoryPaths(root, ProjectFiles(Path(environ.get("ANTSIBLE_STATE_DIR",
                                                                 DEFAULT_STATE))))
    result, owner = list(arguments), ""
    # From the last, so earlier positions stay where they are as one value becomes several.
    for at, named in reversed(found):
        slug, name = _organization_for(config, named, environ)
        organization = config.organizations.get(slug)
        if organization is None or name not in organization.inventories:
            raise NotAnInventory(f"There is no inventory “{name}” in the organization “{slug}”.")
        try:
            given = paths.paths(organization, [name], private, dict(environ))
        except InventoryFailed as error:
            raise NotAnInventory(f"antsible:{named}: {error}") from error
        unreadable = [path for path in given if not os.access(path, os.R_OK)]
        if unreadable:
            raise NotAnInventory(f"antsible:{named}: {unreadable[0]} cannot be read here (a Git "
                                 "project's files are the server's own).")
        flag = result[at - 1] if at > 0 and result[at - 1] in INVENTORY_FLAGS else ""
        if flag:
            result[at - 1:at + 1] = [item for path in given for item in (flag, path)]
        else:
            result[at:at + 1] = [item for path in given for item in ("-i", path)]
        owner = owner or slug
    return result, owner


def tool_for(program: str) -> str | None:
    """The Ansible command an Antsible command name stands for: antsible-playbook and
    ants-playbook alike."""
    name = Path(program).name
    if name.startswith("ants-"):
        name = "antsible-" + name.removeprefix("ants-")
    return TOOLS.get(name)


def main(argv: list[str] | None = None) -> None:
    """Run the Ansible command this one stands for, with Antsible's setup. Never returns."""
    given = list(sys.argv if argv is None else argv)
    tool  = tool_for(given[0])
    if tool is None:
        sys.exit(f"{Path(given[0]).name}: not an Antsible command. "
                 f"These are: {', '.join(sorted(TOOLS))}.")
    program = shutil.which(tool)
    if program is None:
        sys.exit(f"{Path(given[0]).name}: {tool} is not installed here. Install ansible-core.")
    environment = command_environment(tool)
    private = Path(tempfile.mkdtemp(prefix="antsible-inventory-"))
    try:
        arguments, owner = resolve_inventories(given[1:], environment, private)
    except NotAnInventory as error:
        shutil.rmtree(private, ignore_errors=True)
        sys.exit(f"{Path(given[0]).name}: {error}")
    if owner and not environment.get("ANTSIBLE_ORGANIZATION"):
        # Filed under the inventory's organization, so its people see the run.
        environment["ANTSIBLE_ORGANIZATION"] = owner
    runs = environment.get("ANTSIBLE_RUN_DIR", "")
    if tool in RECORDED and runs == SHARED_RUNS:
        # The run is the group's, so the server can read it and remove it later (retention,
        # Delete); the folder is sticky, so other members cannot.
        os.umask(0o002)
        environment["ANTSIBLE_RUN_SHARED"] = "1"
    elif tool in RECORDED and os.path.isdir(SHARED_RUNS) and "ANTSIBLE_RUN_DIR" not in os.environ:
        print(f"{Path(given[0]).name}: recording to {runs}, which the server does not read. "
              "Join the antsible group to have runs show on its Runs page.", file=sys.stderr)
    if arguments == given[1:]:
        shutil.rmtree(private, ignore_errors=True)
        # The person's own command, as they typed it, in place of this one.
        os.execve(program, [program, *arguments], environment)  # noqa: S606
    # Files written for the inventories are removed once the command ends, so it runs as a
    # child rather than in this process's place.
    try:
        done = subprocess.run([program, *arguments], env=environment, check=False)  # noqa: S603
    except KeyboardInterrupt:
        done = subprocess.CompletedProcess([], 130)
    finally:
        shutil.rmtree(private, ignore_errors=True)
    sys.exit(done.returncode)


__all__ = ["TOOLS", "NotAnInventory", "antsible_environment", "command_environment",
           "inventory_arguments", "main", "resolve_inventories", "tool_for"]
