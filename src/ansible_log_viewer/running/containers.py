"""Running Ansible's commands in containers (Podman), one per run, preview or listing.

A run sees only what is mounted into it, each at the same path it has on the server so that
nothing needs translating: its private folder (keys, variables, scratch), its own run folder
(where the callback writes the log), its project's files, and Antsible's plugins, read-only
where it only reads. Other runs, other organizations, the vault and the master key (a key file
or a systemd credential) are not there. The image is the project's environment.

Without Podman, commands run as plain processes, as before, and the Configurations page says
that runs are not separated.
"""

# =============================================================================
# Imports
# =============================================================================

import functools
import os
import secrets
import shutil
import subprocess

from dataclasses import dataclass, field
from pathlib     import Path

from ansible_log_viewer.processes import run_bounded


# =============================================================================
# Constants
# =============================================================================

NAME_PREFIX = "antsible-"
MAX_PROCESSES = 4096
NETWORK_VARIABLE = "ANTSIBLE_CONTAINER_NETWORK"
STOP_S      = 10
# Variables a container takes from its image, never from the server.
FROM_IMAGE  = frozenset({"PATH", "PYTHONHOME"})


# =============================================================================
# Types
# =============================================================================

class EnvironmentNotReady(Exception):
    """A run's environment (its image) is not built yet. The message says what is happening."""


@dataclass(frozen=True)
class Sandbox:
    """Where one command runs: an image, and what it may see (each path read-only unless it
    is listed as writable)."""

    image   : str
    reads   : tuple[Path, ...] = ()
    writes  : tuple[Path, ...] = ()
    name    : str              = field(default_factory=lambda: NAME_PREFIX + secrets.token_hex(6))
    # Podman's own network for each container unless the deployment says otherwise (a server
    # that itself runs in a container may need "host").
    network : str              = field(default_factory=lambda: os.environ.get(NETWORK_VARIABLE, ""))


# =============================================================================
# Core Logic
# =============================================================================

def podman() -> str | None:
    """The podman command, when this server has one."""
    return shutil.which("podman")


@functools.cache
def controllers() -> frozenset[str]:
    """The cgroup controllers podman may use here, for the limits it can set."""
    program = podman()
    if program is None:
        return frozenset()
    try:
        # A list, never a shell; asked once.
        done = run_bounded([program, "info", "--format", "{{.Host.CgroupControllers}}"],
                              env=podman_environment(), capture_output=True, text=True,
                              timeout=60, check=False)
    except subprocess.TimeoutExpired:
        return frozenset()
    return frozenset(done.stdout.strip(" []\n").split())


@functools.cache
def process_limit_works(image: str) -> bool:
    """Whether containers here can have a process limit: podman reports the controller, and a
    tiny container with one starts (nested setups may report a controller they cannot use).
    Tried once per image."""
    program = podman()
    if program is None or "pids" not in controllers():
        return False
    try:
        # A list, never a shell; the image is Antsible's own.
        return run_bounded([program, "run", "--rm", "--network", "none", "--pids-limit",
                               "64", image, "true"], env=podman_environment(),
                              capture_output=True, timeout=120, check=False).returncode == 0
    except subprocess.TimeoutExpired:
        return False


def has_init() -> bool:
    """Whether podman's small init (which reaps what a run leaves behind) is installed."""
    return shutil.which("catatonit") is not None or any(
        Path(place).is_file() for place in ("/usr/libexec/podman/catatonit",
                                             "/usr/lib/podman/catatonit"))


def wrap(command: list[str], env: dict[str, str], cwd: Path, sandbox: Sandbox) -> list[str]:
    """``command`` as a ``podman run`` that sees only the sandbox's paths. The program is found
    in the image, not on the server."""
    program = podman() or "podman"
    rootless = os.geteuid() != 0
    mounts: list[str] = []
    seen: set[Path] = set()
    for path, mode in [*((path, "rw") for path in sandbox.writes),
                       *((path, "ro") for path in sandbox.reads)]:
        resolved = Path(os.path.abspath(path))
        if resolved in seen or not resolved.exists():
            continue
        seen.add(resolved)
        mounts += ["--volume", f"{resolved}:{resolved}:{mode}"]
    inside    = {**env, "ANTSIBLE_CONTAINED": "1"}
    variables = [item for name, value in sorted(inside.items()) if name not in FROM_IMAGE
                 for item in ("--env", f"{name}={value}")]
    return [program, "run", "--rm", *(["--init"] if has_init() else []), "--name", sandbox.name,
            *(["--userns=keep-id"] if rootless else []),
            "--security-opt", "label=disable", "--security-opt", "no-new-privileges",
            "--cap-drop", "all",
            *(["--pids-limit", str(MAX_PROCESSES)] if process_limit_works(sandbox.image) else []),
            *(["--network", sandbox.network] if sandbox.network else []),
            "--workdir", str(cwd), *mounts, *variables,
            sandbox.image, os.path.basename(command[0]), *command[1:]]


def network_options() -> list[str]:
    """The network option the deployment asks for, if any (see Sandbox.network)."""
    network = os.environ.get(NETWORK_VARIABLE, "")
    return ["--network", network] if network else []


def podman_environment() -> dict[str, str]:
    """What podman itself needs from the server's environment (its storage and runtime
    folders); the container's own variables are given on its command line."""
    return {name: os.environ[name] for name in ("PATH", "HOME", "XDG_RUNTIME_DIR", "LANG",
                                                 "CONTAINERS_CONF", "CONTAINERS_STORAGE_CONF")
            if name in os.environ}


def remove(sandbox: Sandbox) -> None:
    """Make sure a sandbox's container is gone, whatever happened to the command."""
    program = podman()
    if program is None:
        return
    # A list, never a shell; the name is Antsible's own.
    run_bounded([program, "rm", "--force", "--ignore", "--time", str(STOP_S),
                    sandbox.name], capture_output=True, timeout=STOP_S + 20, check=False)
