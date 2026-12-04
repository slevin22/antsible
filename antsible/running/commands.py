"""The commands Antsible runs for a launch, and the small environment they run in."""

# =============================================================================
# Imports
# =============================================================================

import hashlib
import os
import shutil

from pathlib import Path

from antsible.config.model        import Template
from antsible.handoff             import Handoff
from antsible.running.ansible_cfg import ProjectConfig, read_project_config, write_config
from antsible.running.launches    import Launch
from antsible.wrappers            import antsible_environment


# =============================================================================
# Constants
# =============================================================================

PACKAGE_FOLDER   = Path(__file__).resolve().parents[1]
ARTIFACTS_FOLDER = "artifacts"
# Where an environment's image has its collections (environments.py, CONTAINERFILE): Ansible's
# own place for them, which ANSIBLE_COLLECTIONS_PATH would otherwise leave out.
IMAGE_COLLECTIONS = "/usr/share/ansible/collections"
# The start of a run's folder for ssh's reused connections (their sockets), kept short.
CONTROL_FOLDER   = "/tmp/antsible-cp"  # noqa: S108 - a fixed, short prefix; each run adds its own
# The verbosity from which a run's SSH says how it connects (which keys it offers, say).
SSH_DEBUG_FROM   = 4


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
    # Each repository's roles/ and collections/, and any more its layout names.
    def mapped(name: str, part: str) -> list[str]:
        return list(launch.project.repositories.get(name, {}).get("layout", {}).get(part, []))
    paths = [str(root / folder) for name, root in roots.items()
             for folder in ["roles", *mapped(name, "roles")]]
    collections = [str(root / folder) for name, root in roots.items()
                   for folder in ["collections", *mapped(name, "collections")]]
    if library is not None:
        collections.append(str(library))
    # Last, so the project's and the library's win: the collections built into the environment.
    collections.append(IMAGE_COLLECTIONS)
    home = private / "home"
    home.mkdir(mode=0o700, exist_ok=True)
    # The repository's ansible.cfg, through the allowlist: Ansible reads only this file.
    root   = roots.get(launch.template.repository)
    config = read_project_config(root, launch.project.cfg_allowed) if root else ProjectConfig()
    return {
        # The same setup the antsible-* commands give Ansible (wrappers.py), so a run behaves
        # the same whoever starts it; then what only Antsible's own runs have.
        **antsible_environment("ansible-playbook", run_dir),
        "ANSIBLE_CONFIG"            : str(write_config(private, config)),
        "PATH"                      : os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME"                      : str(home),
        "LANG"                      : "C.UTF-8",
        "ANTSIBLE_ARTIFACTS"        : str(private / ARTIFACTS_FOLDER),
        "ANTSIBLE_ARTIFACT_LIBRARY" : str(artifact_library or ""),
        "ANSIBLE_NOCOLOR"           : "1",
        "ANSIBLE_LOCAL_TEMP"        : str(private / "tmp"),
        "ANSIBLE_ROLES_PATH"        : os.pathsep.join(paths),
        "ANSIBLE_COLLECTIONS_PATH"  : os.pathsep.join(collections),
        "ANTSIBLE_RUN_ID"           : run_id,
        "ANTSIBLE_ORGANIZATION"     : launch.organization,
        "ANTSIBLE_PROJECT"          : launch.project.slug,
        "ANTSIBLE_SECRET_VARIABLES" : ",".join(sorted({*launch.secrets,
                                                       *handoff.secret_variables})),
        # The names (never the values) of what the person launching typed, so the run can
        # tell when one of their values turns out to be a secret it knows: a probe.
        "ANTSIBLE_TYPED_VARIABLES"  : ",".join(sorted({*launch.variables, *launch.answers})),
        # Where ssh keeps the sockets of the connections it reuses: a short path, since a socket's
        # may be at most about 100 characters and the run's home is deep. Each container has its
        # own /tmp; without one, the service's (PrivateTmp). A project may not set this itself.
        "ANSIBLE_SSH_CONTROL_PATH_DIR": control_folder(run_id),
        # The template's strategy, for plays that name none of their own.
        **({"ANSIBLE_STRATEGY": launch.template.strategy} if launch.template.strategy else {}),
        # ansible-core 2.19 split ssh's own -vvv from -vvvv; a run at 4 gets it, as before.
        **({"ANSIBLE_SSH_VERBOSITY": "3"} if launch.verbosity >= SSH_DEBUG_FROM else {}),
        **handoff.env,
    }


def control_folder(run_id: str) -> str:
    """A run's own short folder for ssh's reused connections."""
    return f"{CONTROL_FOLDER}-{hashlib.sha256(run_id.encode()).hexdigest()[:10]}"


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
