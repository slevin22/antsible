"""Command-line entry point."""

# =============================================================================
# Imports
# =============================================================================

import argparse
import logging
import os

from pathlib import Path

from ansible_log_viewer.events     import DEFAULT_RUN_DIR, EVENTS_FILE, RUN_ID
from ansible_log_viewer.log_writer import write_ordered_log
from ansible_log_viewer.runs       import RunStore
from ansible_log_viewer.server     import ViewerServer


# =============================================================================
# Constants
# =============================================================================

DEFAULT_HOST = "0.0.0.0"
DEFAULT_PORT = 8765
PLUGIN_DIR   = Path(__file__).resolve().parent / "callback_plugins"


# =============================================================================
# Helpers
# =============================================================================

def build_parser() -> argparse.ArgumentParser:
    """Return the argument parser."""
    parser  = argparse.ArgumentParser(prog="ansible-log-viewer", description=__doc__)
    default = os.environ.get("ANSIBLE_LOG_VIEWER_DIR", DEFAULT_RUN_DIR)
    parser.add_argument("--run-dir", type=Path, default=Path(default), help="folder of runs")

    commands = parser.add_subparsers(dest="command", required=True)

    serve = commands.add_parser("serve", help="start the web page")
    serve.add_argument("--host", default=DEFAULT_HOST,            help="address to listen on")
    serve.add_argument("--port", default=DEFAULT_PORT, type=int,  help="port to listen on")

    log = commands.add_parser("log", help="rewrite a run's ordered log")
    log.add_argument("run_id")

    commands.add_parser("plugin-path", help="print the folder for callback_plugins")
    return parser


# =============================================================================
# Core Logic
# =============================================================================

def serve(run_dir: Path, host: str, port: int) -> int:
    """Serve runs until interrupted."""
    server = ViewerServer((host, port), RunStore(run_dir))
    logging.info("Serving %s on http://%s:%d/", run_dir, host, port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logging.info("Stopped")
    finally:
        server.server_close()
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
        return serve(run_dir, arguments.host, arguments.port)
    if arguments.command == "log":
        return rewrite_log(run_dir, arguments.run_id)

    print(PLUGIN_DIR)
    return 0
