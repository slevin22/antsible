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
"""

# =============================================================================
# Imports
# =============================================================================

import os
import shutil
import sys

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
    runs = environment.get("ANTSIBLE_RUN_DIR", "")
    if tool in RECORDED and runs == SHARED_RUNS:
        # Files the server may remove later (retention, Delete): the group's to write.
        os.umask(0o002)
    elif tool in RECORDED and os.path.isdir(SHARED_RUNS) and "ANTSIBLE_RUN_DIR" not in os.environ:
        print(f"{Path(given[0]).name}: recording to {runs}, which the server does not read. "
              "Join the antsible group to have runs show on its Runs page.", file=sys.stderr)
    # The person's own command, as they typed it, in place of this one.
    os.execve(program, [program, *given[1:]], environment)  # noqa: S606


__all__ = ["TOOLS", "antsible_environment", "command_environment", "main", "tool_for"]
