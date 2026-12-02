"""Read-only web server for the viewer."""

# =============================================================================
# Imports
# =============================================================================

import json
import logging
import urllib.parse

from http        import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib     import Path
from typing      import Any

from ansible_log_viewer.log_writer import LOG_ORDERS, PLAYBOOK_ORDER, render
from ansible_log_viewer.runs       import Run, RunStore
from ansible_log_viewer.views      import detail_view, search_view, state_view


# =============================================================================
# Constants
# =============================================================================

WEB_DIR = Path(__file__).parent / "web"

SCRIPTS = ("app.js", "detail.js", "dom.js", "latest.js", "log.js", "logic.js", "motion.js",
           "panels.js", "rows.js", "solo.js", "state.js", "tasks.js")

STATIC_FILES = {
    "/"         : ("index.html", "text/html; charset=utf-8"),
    "/log.html" : ("log.html",   "text/html; charset=utf-8"),
    "/style.css": ("style.css",  "text/css; charset=utf-8"),
    "/ant.svg"  : ("ant.svg",    "image/svg+xml"),
    **{f"/{name}": (name, "text/javascript; charset=utf-8") for name in SCRIPTS},
}

# Task output is untrusted text. Only the page's own files may run or be loaded.
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; "
                               "img-src 'self'; connect-src 'self'; base-uri 'none'; "
                               "frame-ancestors 'none'",
    "X-Content-Type-Options" : "nosniff",
    "Referrer-Policy"        : "no-referrer",
    "Cache-Control"          : "no-store",
}

LOGGER = logging.getLogger(__name__)


# =============================================================================
# Types
# =============================================================================

class NotFound(Exception):
    """The requested thing does not exist."""


# =============================================================================
# Core Logic
# =============================================================================

class ViewerHandler(BaseHTTPRequestHandler):
    """Serves the page and its data. Only GET is implemented."""

    server: "ViewerServer"

    def do_GET(self) -> None:
        """Answer one request."""
        url   = urllib.parse.urlsplit(self.path)
        query = dict(urllib.parse.parse_qsl(url.query))
        try:
            if url.path in STATIC_FILES:
                self._send_static(url.path)
            else:
                self._send_data(url.path.strip("/").split("/"), query)
        except NotFound:
            self._send(HTTPStatus.NOT_FOUND, b"not found\n", "text/plain")
        except (BrokenPipeError, ConnectionResetError):
            LOGGER.debug("client went away")

    def log_message(self, format: str, *args: Any) -> None:
        """Send access messages to the logging system instead of stderr."""
        LOGGER.debug(format, *args)

    # -- routing --------------------------------------------------------------

    def _send_data(self, parts: list[str], query: dict[str, str]) -> None:
        match parts:
            case ["api", "runs"]:
                self._send_json(self.server.store.list_runs())
            case ["api", "runs", run_id, "state"]:
                self._send_state(run_id, query)
            case ["api", "runs", run_id, "cells", cell_id]:
                self._send_detail(run_id, cell_id)
            case ["api", "runs", run_id, "search"]:
                self._send_search(run_id, query.get("q", ""))
            case ["api", "runs", run_id, "log"]:
                self._send_log(run_id, query.get("order", PLAYBOOK_ORDER))
            case _:
                raise NotFound

    def _run(self, run_id: str) -> Run:
        run = self.server.store.get(run_id)
        if run is None:
            raise NotFound
        return run

    def _send_state(self, run_id: str, query: dict[str, str]) -> None:
        since = query.get("since", "0")
        run   = self._run(run_id)
        with run.lock:
            run.refresh()
            view = state_view(run, int(since) if since.isdigit() else 0)
        self._send_json(view)

    def _send_detail(self, run_id: str, cell_id: str) -> None:
        run = self._run(run_id)
        with run.lock:
            run.refresh()
            view = detail_view(run.model, cell_id)
        if view is None:
            raise NotFound
        self._send_json(view)

    def _send_search(self, run_id: str, text: str) -> None:
        run = self._run(run_id)
        with run.lock:
            run.refresh()
            matches = search_view(run.model, text)
        self._send_json(matches)

    def _send_log(self, run_id: str, order: str) -> None:
        if order not in LOG_ORDERS:
            raise NotFound
        run = self._run(run_id)
        with run.lock:
            run.refresh()
            text = render(run.model, order)
        self._send(HTTPStatus.OK, text.encode("utf-8", "replace"), "text/plain; charset=utf-8")

    # -- responses ------------------------------------------------------------

    def _send_static(self, path: str) -> None:
        name, content_type = STATIC_FILES[path]
        self._send(HTTPStatus.OK, (WEB_DIR / name).read_bytes(), content_type)

    def _send_json(self, value: Any) -> None:
        body = json.dumps(value, separators=(",", ":")).encode("ascii")
        self._send(HTTPStatus.OK, body, "application/json")

    def _send(self, status: HTTPStatus, body: bytes, content_type: str) -> None:
        self.send_response(status)
        for name, value in SECURITY_HEADERS.items():
            self.send_header(name, value)
        self.send_header("Content-Type",   content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class ViewerServer(ThreadingHTTPServer):
    """HTTP server that knows where the runs are."""

    daemon_threads = True

    def __init__(self, address: tuple[str, int], store: RunStore) -> None:
        super().__init__(address, ViewerHandler)
        self.store = store
