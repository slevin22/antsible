"""Starting runs: the one module that runs ``ansible-playbook``, and the only one that holds
decrypted secrets, for no longer than it takes to hand them over (docs/SECURITY.md section 3).

A launch is queued, then started when fewer than ``max_parallel`` runs are going. Each run gets
a private folder for its credentials (see ``handoff``), a minimal environment so nothing of the
server's own environment reaches it, and its own process group so that cancelling stops
everything it started. A record of every launch (who asked, for what, and how it went) is kept
in the organization's state folder; secrets never appear in it.
"""

# =============================================================================
# Imports
# =============================================================================

import contextlib
import json
import logging
import os
import secrets
import shutil
import signal
import subprocess
import threading
import time

from dataclasses import replace
from pathlib     import Path
from typing      import Any

from antsible.artifacts           import ArtifactProblem, ArtifactStore
from antsible.config.model        import Organization
from antsible.events              import new_run_id, process_start_time
from antsible.runs                import HOST_PROCESS, keep_place
from antsible.handoff             import (HandoffFailed, forget_variables, hand_over,
                                          secret_of, take_back)
from antsible.vault.sealing       import wipe
from antsible.known_hosts         import KnownHosts
from antsible.library             import Library
from antsible.projects            import ProjectFiles
from antsible.running.commands    import ARTIFACTS_FOLDER, command_for, environment_for
from antsible.running.containers  import (EnvironmentNotReady, podman_environment,
                                          remove, wrap)
from antsible.running.launches    import (CANCELLED, FAILED, FINISHED, INTERRUPTED, QUEUED,
                                          RUNNING, TIMED_OUT,
                                          Launch, LaunchRecord, LaunchRefused, asked_of,
                                          now, refused_variables)
from antsible.running.listings    import INVENTORY_TIMEOUT_S, Listings
from antsible.running.preparation import Preparation
from antsible.running.queue       import RunQueue
from antsible.running.private     import NOT_IN_MEMORY, in_memory, make_private
from antsible.running.records     import LaunchRecords
from antsible.vault.store         import Vault, VaultClosed


# =============================================================================
# Constants
# =============================================================================

MAX_PARALLEL   = 4
CANCEL_GRACE_S = 10
STARTED_POLL_S = 0.2
# SSH keys stay loaded this much longer than a run's time limit, so a run stopped at its limit
# still has them while it stops.
KEY_GRACE_S    = 300
MINUTE_S       = 60
STARTED_LOOK_BYTES = 1024 * 1024

LOGGER = logging.getLogger(__name__)


# =============================================================================
# Core Logic
# =============================================================================

class Runner:
    """Queues and starts runs, and cancels them."""

    def __init__(self, run_dir: Path, state_dir: Path, vault: Vault, files: ProjectFiles,
                 credentials_of: Any, max_parallel: int = MAX_PARALLEL,
                 library: Library | None = None, library_of: Any = None,
                 organization_of: Any = None, config_root: Path | None = None,
                 artifacts: ArtifactStore | None = None, image_of: Any = None) -> None:
        self.run_dir   = run_dir
        self.state_dir = state_dir
        self.files     = files
        self.library   = library
        self.artifacts = artifacts
        self.records   = LaunchRecords(state_dir)
        # Each organization's SSH host keys, which its runs record and check (known_hosts.py).
        self.known_hosts = KnownHosts(state_dir)
        self._prep     = Preparation(self.records, vault, files, credentials_of, library,
                                     library_of, organization_of, config_root, artifacts, image_of)
        self._listings = Listings(self._prep, run_dir)
        self.queue     = RunQueue(max_parallel)
        self._lock     = threading.Lock()
        # Held while a record is read, changed and saved, so two threads never lose a change.
        self._saving   = threading.Lock()
        self._running  : dict[str, subprocess.Popen[bytes]] = {}
        self._cancels  : set[str] = set()
        # What a run that has its turn is doing before Ansible starts (its run folder appears
        # only then): reading its inventories, or starting. For the run page's waiting line.
        self._phases   : dict[str, str] = {}
        self._timed_out: set[str] = set()
        self._prep.sweep()
        self._interrupt_left_over()
        # The organizations' environments, when the server builds them (set by whoever starts
        # the server; routes use it to list and build them).
        self.environments: Any = None
        # Told of each launch's final record (notifications), when the server sets it; the
        # notifier itself, for the server to wire to workflows.
        self.on_end: Any = None
        self.notifier: Any = None
        # Told when a run found that a value its launcher typed holds a secret it knows (the
        # probe guard counts it), when the server sets it.
        self.on_probe: Any = None

    # -- records --------------------------------------------------------------

    def _update(self, record: LaunchRecord, **changes: Any) -> LaunchRecord:
        """Save a change to a launch's latest record, read and written in one step."""
        with self._saving:
            latest  = self.record(record.organization, record.run_id) or record
            changed = replace(latest, **changes)
            self.records.save(changed)
            return changed

    def _interrupt_left_over(self) -> None:
        """Mark launches a stopped server left queued or running as interrupted: nothing is
        running them now, and schedules that wait for them must not wait for ever."""
        for record in self.records.every_record():
            if record.state in (QUEUED, RUNNING):
                self.records.save(replace(record, state=INTERRUPTED, ended_at=now(),
                                          message="The server stopped while this run was "
                                                  f"{record.state}."))

    def stop_all(self) -> None:
        """Stop every running run, as the server stops: their processes are in groups of their
        own, so they would otherwise go on with nobody recording them."""
        with self._lock:
            processes = list(self._running.values())
        for process in processes:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(process.pid, signal.SIGTERM)

    def phase(self, run_id: str) -> str:
        """``inventory`` while a run reads its inventories first, ``starting`` while it gets
        ready otherwise, or empty (waiting its turn, or under way)."""
        return self._phases.get(run_id, "")

    def record(self, organization: str, run_id: str) -> LaunchRecord | None:
        """How a launch in this organization went, or ``None`` for a run Antsible did not start."""
        return self.records.read(organization, run_id)

    def forget(self, organization: str, run_id: str) -> None:
        """Remove a finished launch's record and output. A queued or running one is kept."""
        record = self.record(organization, run_id)
        if record is not None and record.state in (QUEUED, RUNNING):
            return
        self.records.remove(organization, run_id)
        if self.artifacts is not None:
            self.artifacts.forget_run(organization, run_id)

    # -- listing --------------------------------------------------------------

    def keep_inventories(self, store: Any) -> None:
        """Have runs use inventories as ``store`` (an InventoryStore) last read them, reading
        first only what was never read or is older than its cache timeout."""
        self._prep.ready_for_use = store.ready_for_use
        if self._prep.inventory_paths is not None:
            self._prep.inventory_paths.saved_file = store.saved_file

    def offer(self, offers: Any) -> None:
        """Have runs ask ``offers(integration)`` whether the server offers a secret integration
        (instance.yml's integrations) before reading a secret from it."""
        self._prep.offers = offers

    def preview(self, launch: Launch) -> dict[str, Any]:
        """The hosts a launch would run on and the tags its playbook has."""
        return self._listings.preview(launch)

    def inventory(self, launch: Launch, seconds: float) -> dict[str, Any] | str:
        """The template's inventory as Ansible lists it, or why not."""
        return self._listings.inventory(launch, seconds)

    def option_command(self, launch: Launch, path: str, arguments: list[str],
                       seconds: float) -> subprocess.CompletedProcess[str] | str:
        """A project script's output, for a survey question's options, or why not."""
        return self._listings.command(launch, path, arguments, seconds)

    def list_inventory(self, organization: Organization, slug: str, export: bool,
                       seconds: float = INVENTORY_TIMEOUT_S, source: str = "",
                       report: dict[str, Any] | None = None, use_saved: bool = False,
                       saved_only: bool = False, own_vars: bool = False,
                       sources: tuple[str, ...] = (),
                       ) -> dict[str, Any] | str:
        """One named inventory (or one source of it, or some) as Ansible lists it, or why not
        (see Listings.list_inventory)."""
        return self._listings.list_inventory(organization, slug, export, seconds, source,
                                             report, use_saved, saved_only, own_vars, sources)

    # -- launching ------------------------------------------------------------

    def launch(self, launch: Launch) -> str:
        """Queue a run and return its id. It starts as soon as there is room."""
        # A playbook that is missing or does not read is refused here, so whoever launched it
        # is told at once; _start_and_wait looks again, for a run that waited its turn.
        unrunnable = self.files.playbook_problem(launch.organization, launch.project,
                                                 launch.template.repository,
                                                 launch.template.playbook)
        if unrunnable:
            raise LaunchRefused(unrunnable)
        # Every way of starting a run ends here (the page, Run again, a schedule, a webhook, a
        # workflow's step), so a template that needs a limit is held to it for all of them.
        if launch.template.require_limit and not launch.limit.strip():
            raise LaunchRefused(f"{launch.template.name} needs a limit: say which hosts or groups "
                                f"to run on.")
        refused = refused_variables(launch.all_variables(), launch.template.allow_vars)
        if refused:
            raise LaunchRefused(f"These variables change how Ansible connects and cannot be set "
                                f"at launch: {', '.join(refused)}.")
        run_id = f"{new_run_id(launch.template.playbook)}-{secrets.token_hex(3)}"
        record = LaunchRecord(run_id, launch.organization, launch.project.slug,
                              launch.template.slug, launch.who, asked_of(launch), QUEUED, now(),
                              extra=dict(launch.extra))
        self.records.save(record)
        thread = threading.Thread(target=self._run, args=(launch, record), daemon=True,
                                  name=f"run-{run_id}")
        thread.start()
        return run_id

    def _run(self, launch: Launch, record: LaunchRecord) -> None:
        started = self.queue.wait_turn(record.run_id, launch.organization)
        try:
            if not started or record.run_id in self._cancels:
                self._update(record, state=CANCELLED, ended_at=now())
                return
            self._phases[record.run_id] = "starting"
            try:
                self._start_and_wait(launch, record)
            except (HandoffFailed, VaultClosed, OSError, EnvironmentNotReady) as error:
                LOGGER.warning("Run %s could not start: %s", record.run_id, error)
                if isinstance(error, VaultClosed):
                    message = "The vault is closed."
                elif isinstance(error, OSError):
                    message = f"The run could not start: {error.strerror}."
                else:
                    message = str(error)
                self._tell(launch, self._update(record, state=FAILED, ended_at=now(),
                                                message=message))
            except Exception:
                # Never leave a run queued for ever: whatever went wrong, it has ended.
                LOGGER.exception("Run %s could not start", record.run_id)
                self._tell(launch, self._update(record, state=FAILED, ended_at=now(),
                                                message="The run could not start; the server "
                                                        "log says why."))
        finally:
            self._cancels.discard(record.run_id)
            self._phases.pop(record.run_id, None)
            if started:
                self.queue.done()

    def _start_and_wait(self, launch: Launch, record: LaunchRecord) -> None:
        prep    = self._prep
        # A playbook that is missing or does not read would only end the run before it starts,
        # with Ansible's reason unkept: say it instead.
        unrunnable = prep.files.playbook_problem(launch.organization, launch.project,
                                                 launch.template.repository,
                                                 launch.template.playbook)
        if unrunnable:
            raise HandoffFailed(unrunnable)
        base    = prep.private_base(launch.organization)
        if (prep.credentials(launch) or launch.secrets) and not in_memory(base):
            raise HandoffFailed(NOT_IN_MEMORY)
        private = make_private(base, record.run_id, "tmp", ARTIFACTS_FOLDER)
        roots   = prep.files.roots(launch.organization, launch.project)
        limit   = launch.template.time_limit
        # SSH keys stay in the run's agent no longer than the run may take, and a little.
        handoff = hand_over(private, prep.vault.of(launch.organization), prep.credentials(launch),
                            launch.all_variables(), prep.built_in_fields(),
                            prep.credentials_of(launch.organization),
                            lifetime=limit * 60 + KEY_GRACE_S if limit else None,
                            onepassword=prep.offers("onepassword"))
        output  = self.records.output(launch.organization, record.run_id)
        sandbox = None
        known: Path | None = None
        try:
            root    = roots[launch.template.repository]
            env     = environment_for(launch, record.run_id, self.run_dir, private, roots, handoff,
                                      prep.collections(launch, private),
                                      prep.artifact_library(launch))
            self._phases[record.run_id] = "inventory"
            inventories = prep.inventories(launch, private, env)
            self._phases[record.run_id] = "starting"
            command = command_for(launch, root, handoff, inventories)
            # A host's key is recorded the first time and must match after. The run checks
            # against its own copy; what it adds is taken from there when it ends
            # (known_hosts.py), so the organization's file is never the run's to write.
            known = self.known_hosts.copy_for(launch.organization, private)
            env.update(self.known_hosts.ssh_environment(known))
            run_folder = self.run_dir / record.run_id
            run_folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            # Where the run belongs, kept where the run itself cannot write.
            keep_place(self.run_dir, record.run_id, launch.organization, launch.project.slug,
                       launched_by=record.who)
            sandbox = prep.sandbox(launch, private, run_folder)
            if sandbox is not None:
                command, env = wrap(command, env, root, sandbox), podman_environment(env)
            with output.open("wb") as sink:
                os.chmod(output, 0o600)
                # Ansible's own console output is not kept: it is unredacted, and the run's log
                # has all of it. Its errors (a playbook that cannot be read, say) are.
                process = subprocess.Popen(command, cwd=root, env=env,  # noqa: S603 - a list
                                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                           stderr=sink, start_new_session=True)
                with self._lock:
                    self._running[record.run_id] = process
                    # Cancelled while it was being prepared: cancel found nothing to stop then.
                    stop_now = record.run_id in self._cancels
                if stop_now:
                    threading.Thread(target=self._stop, args=(process,), daemon=True).start()
                if sandbox is not None:
                    # The run's own process is the container's; this is the one to watch.
                    (run_folder / HOST_PROCESS).write_text(json.dumps(
                        {"pid": process.pid, "pid_started": process_start_time(process.pid)}))
                self._update(record, state=RUNNING, started_at=now(), pid=process.pid)
                threading.Thread(target=self._forget_when_started,
                                 args=(handoff, run_folder, process), daemon=True,
                                 name=f"forget-{record.run_id}").start()
                code = self._wait(process, record.run_id, limit)
                # Anything the run left running in its own process group goes with it.
                with contextlib.suppress(ProcessLookupError, PermissionError):
                    os.killpg(process.pid, signal.SIGKILL)
        finally:
            with self._lock:
                self._running.pop(record.run_id, None)
            if sandbox is not None:
                remove(sandbox)
            take_back(handoff)
            if known is not None:
                self.known_hosts.learn(launch.organization, known)
            self._keep_artifacts(launch, record, private)
            shutil.rmtree(private, ignore_errors=True)
        cancelled = record.run_id in self._cancels
        timed_out = record.run_id in self._timed_out
        state     = (TIMED_OUT if timed_out else CANCELLED if cancelled
                     else FINISHED if code == 0 else FAILED)
        latest    = self.record(launch.organization, record.run_id) or record
        message   = (f"Stopped after its time limit of {limit} minute{'s' if limit != 1 else ''}."
                     if timed_out else latest.message)
        final = self._update(record, state=state, ended_at=now(), exit_code=code, message=message)
        self._note_probe(launch, record.run_id)
        self._timed_out.discard(record.run_id)
        self._tell(launch, final)

    def _wait(self, process: subprocess.Popen[bytes], run_id: str, limit: int | None) -> int:
        """Wait for a run to end; past its time limit, stop it as a cancel would."""
        if not limit:
            return process.wait()
        try:
            return process.wait(timeout=limit * MINUTE_S)
        except subprocess.TimeoutExpired:
            LOGGER.info("Run %s reached its time limit of %d minutes", run_id, limit)
            self._timed_out.add(run_id)
            self._stop(process)
            return process.wait()

    @staticmethod
    def _forget_when_started(handoff: Any, run_folder: Path, process: Any) -> None:
        """Remove the run's extra-variables file as soon as its first play starts: Ansible has
        read it by then, so it need not stay in the private folder for the whole run."""
        events = run_folder / "events.jsonl"
        while process.poll() is None:
            try:
                with events.open("rb") as handle:
                    if b'"type":"play_start"' in handle.read(STARTED_LOOK_BYTES):
                        forget_variables(handoff)
                        return
            except OSError:
                pass
            time.sleep(STARTED_POLL_S)

    def _note_probe(self, launch: Launch, run_id: str) -> None:
        """Count a probe when the run says a typed value held a secret it knows. Schedules and
        webhooks type nothing, so only people are counted."""
        if self.on_probe is None or launch.who.startswith(("schedule:", "webhook:")):
            return
        try:
            with (self.run_dir / run_id / "events.jsonl").open("rb") as handle:
                found = any(b'"type":"probe"' in line for line in handle)
        except OSError:
            return
        if found:
            try:
                self.on_probe(launch.organization, launch.who)
            except Exception:  # Counting never breaks a run's ending.
                LOGGER.exception("Run %s: its probe could not be counted", run_id)

    def _tell(self, launch: Launch, record: LaunchRecord) -> None:
        if self.on_end is None:
            return
        try:
            self.on_end(launch, record)
        except Exception:  # Telling people never breaks a run's ending.
            LOGGER.exception("Run %s: its notifications failed", record.run_id)

    def secret_values(self, organization: str, names: list[str]) -> list[str]:
        """The secrets of the named credentials, as text, for checking values against what the log
        would mask; never kept or logged. Credentials whose secret cannot be read are left out."""
        credentials, found = self._prep.credentials_of(organization), []
        for name in names:
            credential = credentials.get(name)
            if credential is None:
                continue
            try:
                secret = secret_of(self._prep.vault.of(organization), credential, "secret")
            except (HandoffFailed, VaultClosed, OSError):
                continue
            try:
                found += [bytes(value).decode("utf-8", errors="replace")
                          for value in secret.values() if value]
            finally:
                for value in secret.values():
                    wipe(value)
        return found

    def launch_secrets(self, launch: Launch) -> list[str]:
        """The secrets a launch's run would mask: its template's credentials and its sources'."""
        return self.secret_values(launch.organization, [credential.name for credential
                                                        in self._prep.credentials(launch)])

    def token_of(self, organization: str, name: str) -> str | None:
        """A token credential's secret, for a workflow's webhook step; None when there is no such
        token credential or no secret for it."""
        credential = self._prep.credentials_of(organization).get(name)
        if credential is None or credential.kind != "token":
            return None
        try:
            secret = secret_of(self._prep.vault.of(organization), credential, "token")
        except (HandoffFailed, VaultClosed):
            return None
        try:
            return bytes(secret.get("token", b"")).decode("utf-8") or None
        finally:
            for value in secret.values():
                wipe(value)

    def _keep_artifacts(self, launch: Launch, record: LaunchRecord, private: Path) -> None:
        if self.artifacts is None:
            return
        try:
            self.artifacts.keep_run(launch.organization, record.run_id, private / ARTIFACTS_FOLDER)
            self.artifacts.note_run_reads(launch.organization, launch.project.slug,
                                          launch.template.slug, private / ARTIFACTS_FOLDER)
        except (OSError, ArtifactProblem) as error:
            LOGGER.warning("Run %s: its artifacts could not be kept: %s", record.run_id, error)

    # -- cancelling -----------------------------------------------------------

    def cancel(self, organization: str, run_id: str, who: str) -> bool:
        """Stop a queued or running run: interrupt, then terminate, then kill. False when it is
        not one of this organization's running or queued runs."""
        record = self.record(organization, run_id)
        if record is None or record.state not in (QUEUED, RUNNING):
            return False
        self._cancels.add(run_id)
        self._update(record, cancelled_by=who)
        self.queue.take_out(run_id)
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
