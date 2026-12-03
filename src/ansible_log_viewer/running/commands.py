"""The commands Antsible runs for a launch, and the small environment they run in."""

# =============================================================================
# Imports
# =============================================================================

import os
import shutil

from pathlib import Path

from ansible_log_viewer.config.model     import Template
from ansible_log_viewer.handoff          import Handoff
from ansible_log_viewer.running.ansible_cfg import ProjectConfig, read_project_config, write_config
from ansible_log_viewer.running.launches import Launch


# =============================================================================
# Constants
# =============================================================================

PACKAGE_ROOT     = Path(__file__).resolve().parents[2]
PACKAGE_FOLDER   = Path(__file__).resolve().parents[1]
PLUGIN_DIR       = Path(__file__).resolve().parents[1] / "callback_plugins"
LOOKUP_DIR       = Path(__file__).resolve().parents[1] / "lookup_plugins"
ARTIFACTS_FOLDER = "artifacts"


# =============================================================================
# Core Logic
# =============================================================================

def inventory_of(template: Template, playbook_root: Path) -> list[str]:
    """A template's inventory path, from its repository or the server."""
    inventory = template.inventory
    return [inventory if inventory.startswith("/") else str(playbook_root / inventory)]


def command_for(launch: Launch, playbook_root: Path, handoff: Handoff,
                inventories: list[str] | None = None) -> list[str]:
    """The ansible-playbook command for a launch, as a list. Values come after their options.
    ``inventories`` are the paths of named inventories, which Ansible combines."""
    template  = launch.template
    program   = shutil.which("ansible-playbook") or "ansible-playbook"
    paths     = inventories if inventories is not None else inventory_of(template, playbook_root)
    command   = [program, *(item for path in paths for item in ("--inventory", path)),
                 "--forks", str(template.forks)]
    if launch.limit:
        command += ["--limit", launch.limit]
    if launch.tags:
        command += ["--tags", ",".join(launch.tags)]
    if launch.skip_tags:
        command += ["--skip-tags", ",".join(launch.skip_tags)]
    if launch.check:
        command.append("--check")
    if launch.diff:
        command.append("--diff")
    if template.become:
        command.append("--become")
    if launch.verbosity:
        command.append("-" + "v" * launch.verbosity)
    return [*command, *handoff.arguments, "--", str(playbook_root / template.playbook)]


def environment_for(launch: Launch, run_id: str, run_dir: Path, private: Path,
                    roots: dict[str, Path], handoff: Handoff,
                    library: Path | None = None,
                    artifact_library: Path | None = None) -> dict[str, str]:
    """A small environment: what Ansible and the callback plugin need, and nothing else. The
    project's own collections come before the library's, so they win."""
    paths = [str(root / "roles") for root in roots.values()]
    collections = [str(root / "collections") for root in roots.values()]
    if library is not None:
        collections.append(str(library))
    home = private / "home"
    home.mkdir(mode=0o700, exist_ok=True)
    # The repository's ansible.cfg, through the allowlist: Ansible reads only this file.
    root   = roots.get(launch.template.repository)
    config = read_project_config(root, launch.project.cfg_allowed) if root else ProjectConfig()
    return {
        "ANSIBLE_CONFIG"            : str(write_config(private, config)),
        "PATH"                      : os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME"                      : str(home),
        "LANG"                      : "C.UTF-8",
        "PYTHONPATH"                : str(PACKAGE_ROOT),
        "ANSIBLE_CALLBACK_PLUGINS"  : str(PLUGIN_DIR),
        "ANSIBLE_CALLBACKS_ENABLED" : "log_viewer",
        "ANSIBLE_LOOKUP_PLUGINS"    : str(LOOKUP_DIR),
        "ANTSIBLE_ARTIFACTS"        : str(private / ARTIFACTS_FOLDER),
        "ANTSIBLE_ARTIFACT_LIBRARY" : str(artifact_library or ""),
        "ANSIBLE_LOG_VIEWER_DIR"    : str(run_dir),
        "ANSIBLE_INJECT_INVOCATION" : "True",
        "ANSIBLE_RETRY_FILES_ENABLED": "False",
        "ANSIBLE_NOCOLOR"           : "1",
        "ANSIBLE_LOCAL_TEMP"        : str(private / "tmp"),
        "ANSIBLE_ROLES_PATH"        : os.pathsep.join(paths),
        "ANSIBLE_COLLECTIONS_PATH"  : os.pathsep.join(collections),
        "ANTSIBLE_RUN_ID"           : run_id,
        "ANTSIBLE_ORGANIZATION"     : launch.organization,
        "ANTSIBLE_PROJECT"          : launch.project.slug,
        "ANTSIBLE_SECRET_VARIABLES" : ",".join(sorted({*launch.secrets,
                                                       *handoff.secret_variables})),
        **handoff.env,
    }


def parse_listing(text: str) -> tuple[list[str], list[str]]:
    """Hosts and task tags from ``ansible-playbook --list-hosts --list-tags`` output, each in
    first-seen order across plays."""
    hosts: dict[str, None] = {}
    tags : dict[str, None] = {}
    in_hosts = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("hosts (") and stripped.endswith(":"):
            in_hosts = True
            continue
        if stripped.startswith("TASK TAGS:"):
            in_hosts = False
            inside   = stripped.removeprefix("TASK TAGS:").strip().strip("[]")
            tags.update(dict.fromkeys(tag.strip() for tag in inside.split(",") if tag.strip()))
            continue
        if in_hosts and stripped and ":" not in stripped:
            hosts[stripped] = None
        elif in_hosts:
            in_hosts = False
    return list(hosts), list(tags)
