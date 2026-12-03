"""Starting runs: the one module that runs ``ansible-playbook``, and the only one that holds
decrypted secrets, for no longer than it takes to hand them over (docs/SECURITY.md section 3).

A launch is queued, then started when fewer than ``max_parallel`` runs are going. Each run gets
a private folder for its keys (see ``handoff``), a minimal environment so nothing of the
server's own environment reaches it, and its own process group so that cancelling stops
everything it started. A record of every launch (who asked, for what, and how it went) is kept
in the organization's state folder; secrets never appear in it.
"""

# =============================================================================
# Imports
# =============================================================================

import contextlib
import datetime
import json
import logging
import os
import secrets
import shutil
import signal
import subprocess
import threading
import time

from dataclasses import asdict, dataclass, field, replace
from pathlib     import Path
from typing      import Any

from ansible_log_viewer.artifacts    import ArtifactProblem, ArtifactStore
from ansible_log_viewer.config.kinds import CONNECTION_VARIABLE
from ansible_log_viewer.config.model import KEY_KINDS, Key, Organization, Project, Template
from ansible_log_viewer.events       import new_run_id
from ansible_log_viewer.inventories  import InventoryFailed, InventoryPaths, keys_for
from ansible_log_viewer.library      import Library
from ansible_log_viewer.handoff      import HandoffFailed, Handoff, hand_over, shred, take_back
from ansible_log_viewer.projects     import ProjectFiles
from ansible_log_viewer.vault.store  import Vault, VaultClosed


# =============================================================================
# Constants
# =============================================================================

PACKAGE_ROOT      = Path(__file__).resolve().parents[1]
PLUGIN_DIR        = Path(__file__).resolve().parent / "callback_plugins"
LOOKUP_DIR        = Path(__file__).resolve().parent / "lookup_plugins"
ARTIFACTS_FOLDER  = "artifacts"
ORGS_FOLDER       = "orgs"
LAUNCH_FOLDER     = "launches"
PRIVATE_FOLDER    = "private"
MAX_PARALLEL      = 4
CANCEL_GRACE_S    = 10
PREVIEW_TIMEOUT_S = 30
INVENTORY_TIMEOUT_S = 120

QUEUED    = "queued"
RUNNING   = "running"
FINISHED  = "finished"
FAILED    = "failed"
CANCELLED = "cancelled"

LOGGER = logging.getLogger(__name__)


# =============================================================================
# Types
# =============================================================================

class LaunchRefused(Exception):
    """A launch was not allowed. The message says why, safe to show the person."""


@dataclass(frozen=True)
class Launch:
    """What someone asked to run. Values they could not change are the template's."""

    organization: str
    project     : Project
    template    : Template
    who         : str
    limit       : str
    tags        : tuple[str, ...]
    skip_tags   : tuple[str, ...]
    check       : bool
    diff        : bool
    verbosity   : int
    variables   : dict[str, Any]
    answers     : dict[str, Any] = field(default_factory=dict)
    secrets     : dict[str, Any] = field(default_factory=dict)
    preset      : str            = ""
    extra       : dict[str, Any] = field(default_factory=dict)

    def all_variables(self) -> dict[str, Any]:
        """What the run is given as extra variables: launch values, then survey answers."""
        return {**self.variables, **self.answers, **self.secrets}


@dataclass
class LaunchRecord:
    """How a launch went, kept beside the run. No secrets."""

    run_id      : str
    organization: str
    project     : str
    template    : str
    who         : str
    asked       : dict[str, Any]
    state       : str
    queued_at   : str
    started_at  : str        = ""
    ended_at    : str        = ""
    exit_code   : int | None = None
    message     : str        = ""
    cancelled_by: str        = ""
    pid         : int | None = None
    extra       : dict[str, Any] = field(default_factory=dict)


# =============================================================================
# Helpers
# =============================================================================

def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def refused_variables(variables: dict[str, Any], allowed: tuple[str, ...]) -> list[str]:
    """Launch variables that would change how Ansible connects, and are not allowed."""
    return sorted(name for name in variables
                  if CONNECTION_VARIABLE.match(name) and name not in allowed)


def asked_of(launch: Launch) -> dict[str, Any]:
    """What was asked, as shown on the run page."""
    return {"limit": launch.limit, "tags": list(launch.tags), "skip_tags": list(launch.skip_tags),
            "check": launch.check, "diff": launch.diff, "verbosity": launch.verbosity,
            "variables": launch.variables, "answers": launch.answers,
            "secret_answers": sorted(launch.secrets), "preset": launch.preset}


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
    return {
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


# =============================================================================
# Core Logic
# =============================================================================

class Runner:
    """Queues and starts runs, and cancels them."""

    def __init__(self, run_dir: Path, state_dir: Path, vault: Vault, files: ProjectFiles,
                 keys_of: Any, max_parallel: int = MAX_PARALLEL,
                 library: Library | None = None, library_of: Any = None,
                 organization_of: Any = None, config_root: Path | None = None,
                 artifacts: ArtifactStore | None = None) -> None:
        self.run_dir   = run_dir
        self.state_dir = state_dir
        self.files     = files
        self._state    = state_dir / ORGS_FOLDER
        self._vault    = vault
        self._files    = files
        self._keys_of  = keys_of
        self.library   = library
        self._library_of: Any = library_of or (lambda _organization: {})
        self._organization_of: Any = organization_of or (lambda _organization: None)
        self.artifacts = artifacts
        self._inventory_paths = InventoryPaths(config_root, files) if config_root else None
        self._slots    = threading.BoundedSemaphore(max_parallel)
        self._lock     = threading.Lock()
        self._running  : dict[str, subprocess.Popen[bytes]] = {}
        self._cancels  : set[str] = set()
        self._sweep()

    # -- private folders ------------------------------------------------------

    def _collections(self, launch: Launch, private: Path) -> Path | None:
        """A collections folder holding only the library collections the project ticked."""
        if self.library is None or not launch.project.collections:
            return None
        versions = self._library_of(launch.organization)
        wanted = {name: versions[name] for name in launch.project.collections if name in versions}
        return self.library.collections_path(launch.organization, wanted, private / "library")

    def _private_base(self, organization: str) -> Path:
        """Where runs' private folders go: memory-backed $XDG_RUNTIME_DIR when there is one."""
        runtime = os.environ.get("XDG_RUNTIME_DIR")
        if runtime and os.access(runtime, os.W_OK):
            return Path(runtime) / "antsible" / organization
        return self._launches(organization) / PRIVATE_FOLDER

    def _sweep(self) -> None:
        """Remove private folders left by runs a stopped server never cleaned up after."""
        runtime = os.environ.get("XDG_RUNTIME_DIR")
        bases   = [*self._state.glob(f"*/{LAUNCH_FOLDER}/{PRIVATE_FOLDER}")]
        if runtime:
            bases += [path for path in (Path(runtime) / "antsible").glob("*") if path.is_dir()]
        for base in bases:
            for leftover in base.iterdir():
                for path in leftover.rglob("*"):
                    if path.is_symlink() or path.is_file():
                        shred(path)
                shutil.rmtree(leftover, ignore_errors=True)

    # -- records --------------------------------------------------------------

    def _launches(self, organization: str) -> Path:
        folder = self._state / organization / LAUNCH_FOLDER
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        return folder

    def _save(self, record: LaunchRecord) -> None:
        path      = self._launches(record.organization) / f"{record.run_id}.json"
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(asdict(record)))
        os.replace(temporary, path)

    def record(self, organization: str, run_id: str) -> LaunchRecord | None:
        """How a launch in this organization went, or ``None`` for a run Antsible did not start."""
        path = self._state / organization / LAUNCH_FOLDER / f"{run_id}.json"
        try:
            return LaunchRecord(**json.loads(path.read_text()))
        except (OSError, ValueError, TypeError):
            return None

    # -- launching ------------------------------------------------------------

    def launch(self, launch: Launch) -> str:
        """Queue a run and return its id. It starts as soon as there is room."""
        refused = refused_variables(launch.all_variables(), launch.template.allow_vars)
        if refused:
            raise LaunchRefused(f"These variables change how Ansible connects and cannot be set "
                                f"at launch: {', '.join(refused)}.")
        run_id = f"{new_run_id(launch.template.playbook)}-{secrets.token_hex(3)}"
        record = LaunchRecord(run_id, launch.organization, launch.project.slug,
                              launch.template.slug, launch.who, asked_of(launch), QUEUED, _now(),
                              extra=dict(launch.extra))
        self._save(record)
        thread = threading.Thread(target=self._run, args=(launch, record), daemon=True,
                                  name=f"run-{run_id}")
        thread.start()
        return run_id

    def _run(self, launch: Launch, record: LaunchRecord) -> None:
        with self._slots:
            if record.run_id in self._cancels:
                self._save(replace(record, state=CANCELLED, ended_at=_now()))
                return
            try:
                self._start_and_wait(launch, record)
            except (HandoffFailed, VaultClosed, OSError) as error:
                LOGGER.warning("Run %s could not start: %s", record.run_id, error)
                message = str(error) if isinstance(error, HandoffFailed) else (
                    "The vault is closed." if isinstance(error, VaultClosed)
                    else f"The run could not start: {error.strerror}.")
                self._save(replace(record, state=FAILED, ended_at=_now(), message=message))

    def _keys(self, launch: Launch) -> list[Key]:
        """The template's keys, then those its inventories' dynamic sources need."""
        keys  = self._keys_of(launch.organization)
        found = self._organization_of(launch.organization)
        extra = keys_for(found, launch.template.inventories) if found is not None else []
        names = [*launch.template.keys, *(name for name in extra
                                          if name not in launch.template.keys)]
        return [keys[name] for name in names if name in keys]

    def _artifact_library(self, launch: Launch) -> Path | None:
        """The project's versioned files, which its runs may read."""
        if self.artifacts is None:
            return None
        return self.artifacts.library_folder(launch.organization, launch.project.slug)

    def _inventories(self, launch: Launch, private: Path, env: dict[str, str],
                     ) -> list[str] | None:
        """The paths of the template's named inventories, or None when it names a path."""
        if not launch.template.inventories:
            return None
        found = self._organization_of(launch.organization)
        if found is None or self._inventory_paths is None:
            raise InventoryFailed("Named inventories cannot be read on this server.")
        return self._inventory_paths.paths(found, launch.template.inventories, private, env)

    def _start_and_wait(self, launch: Launch, record: LaunchRecord) -> None:
        private = self._private_base(launch.organization) / record.run_id
        private.mkdir(mode=0o700, parents=True)
        (private / "tmp").mkdir(mode=0o700)
        (private / ARTIFACTS_FOLDER).mkdir(mode=0o700)
        roots   = self._files.roots(launch.organization, launch.project)
        first   = {kind: needed[0] for kind, (needed, _) in KEY_KINDS.items()}  # built-ins
        handoff = hand_over(private, self._vault.of(launch.organization), self._keys(launch),
                            launch.all_variables(), first, self._keys_of(launch.organization))
        output  = self._launches(launch.organization) / f"{record.run_id}.out"
        try:
            root    = roots[launch.template.repository]
            env     = environment_for(launch, record.run_id, self.run_dir, private, roots, handoff,
                                      self._collections(launch, private),
                                      self._artifact_library(launch))
            command = command_for(launch, root, handoff, self._inventories(launch, private, env))
            with output.open("wb") as sink:
                os.chmod(output, 0o600)
                process = subprocess.Popen(command, cwd=root, env=env,  # noqa: S603 - a list
                                           stdin=subprocess.DEVNULL, stdout=sink,
                                           stderr=subprocess.STDOUT, start_new_session=True)
                with self._lock:
                    self._running[record.run_id] = process
                self._save(replace(record, state=RUNNING, started_at=_now(), pid=process.pid))
                code = process.wait()
                # Anything the run left running in its own process group goes with it.
                with contextlib.suppress(ProcessLookupError, PermissionError):
                    os.killpg(process.pid, signal.SIGKILL)
        finally:
            with self._lock:
                self._running.pop(record.run_id, None)
            take_back(handoff)
            if self.artifacts is not None:
                try:
                    self.artifacts.keep_run(launch.organization, record.run_id,
                                            private / ARTIFACTS_FOLDER)
                except (OSError, ArtifactProblem) as error:
                    LOGGER.warning("Run %s: its artifacts could not be kept: %s",
                                   record.run_id, error)
            shutil.rmtree(private, ignore_errors=True)
        cancelled = record.run_id in self._cancels
        state     = CANCELLED if cancelled else FINISHED if code == 0 else FAILED
        latest    = self.record(launch.organization, record.run_id) or record
        self._save(replace(latest, state=state, ended_at=_now(), exit_code=code))

    # -- previewing -----------------------------------------------------------

    def _ask_ansible(self, launch: Launch, command_of: Any, seconds: float,
                     ) -> subprocess.CompletedProcess[str] | str:
        """Run a listing command for a launch without starting a run, or say why it failed.

        Only vault passwords are handed over, since inventories may need them; the recording
        plugin is not enabled, so a listing never becomes a run.
        """
        run_id  = f"preview-{secrets.token_hex(4)}"
        private = self._private_base(launch.organization) / run_id
        private.mkdir(mode=0o700, parents=True)
        roots   = self._files.roots(launch.organization, launch.project)
        # Vault passwords, since inventories may need them, and what dynamic sources need.
        found   = self._organization_of(launch.organization)
        sources = set(keys_for(found, launch.template.inventories)) if found is not None else set()
        keys    = [key for key in self._keys(launch) if key.kind == "vault" or key.name in sources]
        first   = {kind: needed[0] for kind, (needed, _) in KEY_KINDS.items()}  # built-ins
        try:
            handoff = hand_over(private, self._vault.of(launch.organization), keys, {}, first,
                                self._keys_of(launch.organization))
        except (HandoffFailed, VaultClosed) as error:
            shutil.rmtree(private, ignore_errors=True)
            return str(error) or "The vault is closed."
        try:
            root    = roots[launch.template.repository]
            env = environment_for(launch, run_id, self.run_dir, private, roots, handoff,
                                  self._collections(launch, private))
            for name in ("ANSIBLE_CALLBACK_PLUGINS", "ANSIBLE_CALLBACKS_ENABLED"):
                env.pop(name)
            command = command_of(root, handoff, self._inventories(launch, private, env))
            return subprocess.run(command, cwd=root, env=env, capture_output=True,  # noqa: S603
                                  text=True, timeout=seconds, check=False)
        except subprocess.TimeoutExpired:
            return "Ansible took too long to answer."
        except HandoffFailed as error:
            return str(error)
        finally:
            take_back(handoff)
            shutil.rmtree(private, ignore_errors=True)

    @staticmethod
    def _last_error(done: subprocess.CompletedProcess[str]) -> str:
        if done.returncode == 0:
            return ""
        return (done.stderr.strip().splitlines() or ["failed"])[-1][:500]

    def preview(self, launch: Launch) -> dict[str, Any]:
        """The hosts a launch would run on and the tags its playbook has, from Ansible itself."""
        def command_of(root: Path, handoff: Handoff, paths: list[str] | None) -> list[str]:
            command = command_for(launch, root, handoff, paths)
            command[-2:-2] = ["--list-hosts", "--list-tags"]
            return command
        done = self._ask_ansible(launch, command_of, PREVIEW_TIMEOUT_S)
        if isinstance(done, str):
            return {"hosts": [], "tags": [], "error": done}
        hosts, tags = parse_listing(done.stdout)
        return {"hosts": hosts, "tags": tags, "error": self._last_error(done)}

    def inventory(self, launch: Launch, seconds: float) -> dict[str, Any] | str:
        """The template's inventory as ``ansible-inventory --list`` gives it, or why not."""
        def command_of(root: Path, handoff: Handoff, paths: list[str] | None) -> list[str]:
            places  = paths if paths is not None else inventory_of(launch.template, root)
            program = shutil.which("ansible-inventory") or "ansible-inventory"
            given   = [item for place in places for item in ("--inventory", place)]
            return [program, "--list", *given, *handoff.arguments]
        done = self._ask_ansible(launch, command_of, seconds)
        if isinstance(done, str):
            return done
        if done.returncode != 0:
            return self._last_error(done)
        try:
            listing = json.loads(done.stdout)
        except ValueError:
            return "Ansible's inventory listing could not be read."
        return listing if isinstance(listing, dict) else "Ansible's inventory listing was empty."

    def list_inventory(self, organization: Organization, slug: str, export: bool,
                       seconds: float = INVENTORY_TIMEOUT_S) -> dict[str, Any] | str:
        """One named inventory as ``ansible-inventory --list`` gives it (``--export`` keeps
        group variables on their groups), with the keys its sources need, or why not."""
        if self._inventory_paths is None:
            return "Named inventories cannot be read on this server."
        private = self._private_base(organization.slug) / f"inventory-{secrets.token_hex(4)}"
        private.mkdir(mode=0o700, parents=True)
        (private / "home").mkdir(mode=0o700)
        keys = [organization.keys[name] for name in keys_for(organization, [slug])
                if name in organization.keys]
        try:
            handoff = hand_over(private, self._vault.of(organization.slug), keys, {}, {},
                                organization.keys)
        except (HandoffFailed, VaultClosed) as error:
            shutil.rmtree(private, ignore_errors=True)
            return str(error) or "The vault is closed."
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(private / "home"),
               "LANG": "C.UTF-8", "ANSIBLE_NOCOLOR": "1", "ANSIBLE_LOCAL_TEMP": str(private),
               "ANSIBLE_INVENTORY_UNPARSED_WARNING": "False", **handoff.env}
        try:
            paths   = self._inventory_paths.paths(organization, [slug], private, env)
            program = shutil.which("ansible-inventory") or "ansible-inventory"
            given   = [item for path in paths for item in ("--inventory", path)]
            # Of the handoff's arguments, ansible-inventory takes only vault password files.
            pairs   = zip(handoff.arguments, handoff.arguments[1:], strict=False)
            vaults  = [item for option, value in pairs if option == "--vault-password-file"
                       for item in (option, value)]
            done = subprocess.run([program, "--list", *(["--export"] if export else []),  # noqa: S603
                                   *given, *vaults], cwd=private, env=env, capture_output=True,
                                  text=True, timeout=seconds, check=False)
        except subprocess.TimeoutExpired:
            return "Ansible took too long to read the inventory."
        except HandoffFailed as error:
            return str(error)
        finally:
            take_back(handoff)
            shutil.rmtree(private, ignore_errors=True)
        if done.returncode != 0:
            return self._last_error(done)
        try:
            listing = json.loads(done.stdout)
        except ValueError:
            return "Ansible's inventory listing could not be read."
        return listing if isinstance(listing, dict) else "Ansible's inventory listing was empty."

    def forget(self, organization: str, run_id: str) -> None:
        """Remove a finished launch's record and output. A queued or running one is kept."""
        record = self.record(organization, run_id)
        if record is not None and record.state in (QUEUED, RUNNING):
            return
        for suffix in (".json", ".out"):
            (self._launches(organization) / f"{run_id}{suffix}").unlink(missing_ok=True)
        if self.artifacts is not None:
            self.artifacts.forget_run(organization, run_id)

    # -- cancelling -----------------------------------------------------------

    def cancel(self, organization: str, run_id: str, who: str) -> bool:
        """Stop a queued or running run: interrupt, then terminate, then kill. False when it is
        not one of this organization's running or queued runs."""
        record = self.record(organization, run_id)
        if record is None or record.state not in (QUEUED, RUNNING):
            return False
        self._cancels.add(run_id)
        self._save(replace(record, cancelled_by=who))
        with self._lock:
            process = self._running.get(run_id)
        if process is not None:
            threading.Thread(target=self._stop, args=(process,), daemon=True).start()
        return True

    @staticmethod
    def _stop(process: subprocess.Popen[bytes]) -> None:
        for sent in (signal.SIGINT, signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(process.pid, sent)
            except ProcessLookupError:
                return
            deadline = time.monotonic() + CANCEL_GRACE_S
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    return
                time.sleep(0.2)
