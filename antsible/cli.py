"""Command-line entry point."""

# =============================================================================
# Imports
# =============================================================================

import argparse
import logging
import os
import signal
import sys

from pathlib import Path

from antsible.activity           import ActivityLog
from antsible.artifacts          import ArtifactStore
from antsible.auth.service       import AuthService
from antsible.auth.settings      import InvalidSettings, tls_context
from antsible.config.examples    import copy_examples, make_default_organization
from antsible.config.model       import Credential
from antsible.config.watcher     import ConfigWatcher
from antsible.events             import EVENTS_FILE, RUN_ID
from antsible.hardening          import harden_process
from antsible.library            import Library
from antsible.log_writer         import write_ordered_log
from antsible.routes.orgs        import OrgRoutes, note_config_changes
from antsible.projects           import ProjectFiles
from antsible.retention          import Retention
from antsible.config.history     import ConfigHistory
from antsible.environments       import Environments
from antsible.notifications      import Notifier
from antsible.running            import Runner
from antsible.running.containers import podman
from antsible.runs               import RunStore
from antsible.server             import AntsibleServer
from antsible.vault.master       import (DEFAULT_KEY_FILE, MasterKeyProblem, create_key_file,
                                         load_master_key)
from antsible.vault.store        import Vault


# =============================================================================
# Constants
# =============================================================================

DEFAULT_HOST   = "0.0.0.0"
DEFAULT_PORT   = 8765
# Where a server keeps its configuration and state: the system's places, as the packages install
# it (a person trying it out may pass folders of their own).
DEFAULT_CONFIG = "/etc/antsible"
DEFAULT_STATE  = "/var/lib/antsible"
DEFAULT_RUNS   = "/var/lib/antsible/runs"
CONFIG_FOLDER  = "antsible.d"
PLUGIN_DIR     = Path(__file__).resolve().parent / "callback_plugins"


# =============================================================================
# Helpers
# =============================================================================

def build_parser() -> argparse.ArgumentParser:
    """Return the argument parser."""
    parser  = argparse.ArgumentParser(prog="antsible-server", description=__doc__)
    default = os.environ.get("ANTSIBLE_RUN_DIR", DEFAULT_RUNS)
    parser.add_argument("--run-dir", type=Path, default=Path(default), help="folder of runs")

    commands = parser.add_subparsers(dest="command", required=True)

    serve = commands.add_parser("serve", help="start the web page")
    serve.add_argument("--host", default=DEFAULT_HOST,            help="address to listen on")
    serve.add_argument("--port", default=DEFAULT_PORT, type=int,  help="port to listen on")
    serve.add_argument("--config-dir", type=Path, default=Path(DEFAULT_CONFIG),
                       help=f"folder for settings, with organizations in {CONFIG_FOLDER}/")
    serve.add_argument("--state-dir", type=Path, default=Path(DEFAULT_STATE),
                       help="folder for the activity log, the vault and other state")
    serve.add_argument("--master-key", type=Path, default=None,
                       help=f"the vault's master key file (default: the systemd credential, "
                            f"then {DEFAULT_KEY_FILE})")

    log = commands.add_parser("log", help="rewrite a run's ordered log")
    log.add_argument("run_id")

    commands.add_parser("plugin-path", help="print the folder for callback_plugins")

    code = commands.add_parser("setup-code", help="make a setup code, valid once for 15 "
                                                    "minutes, to make or replace an administrator")
    code.add_argument("--state-dir", type=Path, default=Path(DEFAULT_STATE),
                      help=f"the server's state folder (default {DEFAULT_STATE})")

    key = commands.add_parser("make-master-key", help="create the vault's master key file")
    key.add_argument("path", type=Path, nargs="?", default=DEFAULT_KEY_FILE,
                     help=f"where to write it (default {DEFAULT_KEY_FILE})")
    return parser


# =============================================================================
# Core Logic
# =============================================================================

def setup_code(state_dir: Path) -> int:
    """Print a new setup code for the running server, valid once for a while."""
    from antsible.auth.service import CODE_MINUTES, write_setup_code
    try:
        code, _ = write_setup_code(state_dir)
    except OSError as error:
        print(f"Could not write a setup code in {state_dir}: {error.strerror}. Run this as root "
              f"or as the server's user.", file=sys.stderr)
        return 1
    print(f"Setup code (works once, for {CODE_MINUTES} minutes): {code}")
    print("Enter it under “Lost access? Use a setup code” on the sign-in page.")
    return 0


def library_of(watcher: ConfigWatcher, organization: str) -> dict[str, str]:
    """An organization's library collections and versions, from the current config."""
    found = watcher.config.organizations.get(organization)
    return dict(found.library) if found is not None else {}


def credentials_of(watcher: ConfigWatcher, organization: str) -> dict[str, Credential]:
    """An organization's credentials as the config now says, for the runner."""
    found = watcher.config.organizations.get(organization)
    return dict(found.credentials) if found is not None else {}


def open_vault(state_dir: Path, key_file: Path | None) -> Vault | None:
    """The vault, closed when there is no master key; ``None`` when a key exists but is unusable."""
    try:
        master = load_master_key(key_file)
    except (MasterKeyProblem, OSError) as error:
        logging.error("Not starting: the vault's master key cannot be used: %s", error)
        return None
    if master is None:
        logging.warning("The vault is closed: no master key (see make-master-key)")
    else:
        logging.info("Vault opened with master key %s from %s", master.id, master.source)
    return Vault(state_dir, master)


def serve(run_dir: Path, host: str, port: int, config_dir: Path, state_dir: Path,
          key_file: Path | None) -> int:
    """Serve runs until interrupted."""
    try:
        auth    = AuthService(config_dir, state_dir=state_dir)
        context = tls_context(auth.settings, config_dir)
    except InvalidSettings as error:
        for problem in error.problems:
            logging.error("%s", problem)
        logging.error("Not starting: fix or remove the settings in %s", config_dir)
        return 1

    harden_process()
    vault = open_vault(state_dir, key_file)
    if vault is None:
        return 1

    # Example files of every kind, beside antsible.d/ (never loaded), on the first start only.
    copy_examples(config_dir)
    # A first start gets one organization to work in, before history records the folder.
    make_default_organization(config_dir / CONFIG_FOLDER)
    activity = ActivityLog(state_dir)
    history  = ConfigHistory(config_dir / CONFIG_FOLDER)
    history.start()
    watcher  = ConfigWatcher(config_dir / CONFIG_FOLDER, note_config_changes(activity, history))
    for found in watcher.config.problems:
        logging.warning("Config %s line %d: %s", found.file, found.line, found.message)
    watcher.start()

    orgs    = OrgRoutes(watcher, activity, auth)
    orgs.history = history
    files   = ProjectFiles(state_dir)
    library = Library(state_dir)
    environments = Environments(state_dir, library)
    # Environments runs will use are built at once, not on a first run that then has to wait.
    watcher.listen(environments.prepare)
    library.installed = lambda: environments.prepare(watcher.config)
    runner = Runner(run_dir, state_dir, vault, files, lambda slug: credentials_of(watcher, slug),
                    library=library, library_of=lambda slug: library_of(watcher, slug),
                    organization_of=lambda slug: watcher.config.organizations.get(slug),
                    config_root=watcher.root, artifacts=ArtifactStore(state_dir),
                    image_of=lambda slug, project: environments.image_for(
                        watcher.config.organizations.get(slug), watcher.config.instance, project))
    runner.environments = environments
    runner.offer(lambda integration: watcher.config.instance.offers(integration))
    runner.notifier = Notifier(state_dir, auth, watcher.root, run_dir)
    if podman() is None:
        logging.warning("Podman is not installed, so runs are not separated from this server: "
                        "each runs as a plain process (see docs/SECURITY.md, section 5).")
    server = AntsibleServer((host, port), RunStore(run_dir), auth, orgs, context, vault, files,
                          runner)
    if server.scheduler is not None:
        server.scheduler.start()
    Retention(lambda: watcher.config, server.store, orgs.activity, runner.forget).start()
    scheme = "https" if context else "http"
    logging.info("Serving %s on %s://%s:%d/", run_dir, scheme, host, port)
    # systemd (and podman) stop the server with SIGTERM: stop as Ctrl+C does, so the runs it
    # was recording are stopped too rather than left going with nobody watching.
    signal.signal(signal.SIGTERM, _stop_serving)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logging.info("Stopped")
    finally:
        runner.stop_all()
        server.server_close()
    return 0


def _stop_serving(_signal: int, _frame: object) -> None:
    raise KeyboardInterrupt


def make_master_key(path: Path) -> int:
    """Create the vault's master key file, readable only by its owner. Never overwrites one."""
    try:
        made = create_key_file(path)
    except FileExistsError:
        logging.error("%s already exists; it was left as it is", path)
        return 1
    except OSError as error:
        logging.error("Could not write %s: %s", path, error.strerror)
        return 1
    logging.info("Master key %s written to %s (mode 0400). Keep a copy somewhere safe: "
                 "without it, the vault cannot be opened.", made, path)
    return 0


def rewrite_log(run_dir: Path, run_id: str) -> int:
    """Rebuild one run's ordered log, for runs that were killed outright."""
    if not RUN_ID.match(run_id) or not (run_dir / run_id / EVENTS_FILE).is_file():
        logging.error("No run named %s in %s", run_id, run_dir)
        return 1
    print(write_ordered_log(run_dir / run_id))
    return 0


# =============================================================================
# Entry Point
# =============================================================================

def main() -> int:
    """Parse arguments and run the chosen command."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    arguments = build_parser().parse_args()
    run_dir   = arguments.run_dir.expanduser()

    if arguments.command == "serve":
        return serve(run_dir, arguments.host, arguments.port,
                     arguments.config_dir.expanduser(), arguments.state_dir.expanduser(),
                     arguments.master_key)
    if arguments.command == "log":
        return rewrite_log(run_dir, arguments.run_id)
    if arguments.command == "make-master-key":
        return make_master_key(arguments.path)
    if arguments.command == "setup-code":
        return setup_code(arguments.state_dir.expanduser())

    print(PLUGIN_DIR)
    return 0
