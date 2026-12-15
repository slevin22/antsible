"""Antsible's web server: its pages, and the API they and scripts use.

Every request for an organization's data passes through ``OrgRoutes``, which decides what the
person may see; a run is shown only to people who may view its organization or project.
"""

# =============================================================================
# Imports
# =============================================================================

import contextlib
import functools
import gzip
import hashlib
import ipaddress
import json
import logging
import os
import secrets
import shutil
import socket
import ssl
import sys
import time
import urllib.parse

from collections.abc import Callable
from http            import HTTPStatus
from http.server     import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib         import Path
from typing          import Any

from antsible                     import STAGE, __version__
from antsible.artifacts           import ArtifactProblem
from antsible.auth.identity       import Identity
from antsible.auth.service        import AuthService
from antsible.auth.tokens         import TokenStore
from antsible.config.edits        import ConfigEdits
from antsible.home                import home_view
from antsible.inventory_store     import InventoryStore
from antsible.library             import Library
from antsible.limits              import RateLimit
from antsible.log_writer          import LOG_ORDERS, PLAYBOOK_ORDER, render
from antsible.notifications       import wire
from antsible.org_removal         import OrgRemoval
from antsible.preferences         import Preferences
from antsible.probes              import ProbeGuard
from antsible.problems            import CONTENT_TYPE as PROBLEM_TYPE, as_problem, is_problem
from antsible.projects            import ProjectFiles
from antsible.request_info        import RequestInfo, describe, on_local_network
from antsible.routes.artifacts    import ArtifactRoutes
from antsible.routes.auth         import AuthRoutes, Reply, sign_in_address
from antsible.routes.credentials  import CredentialRoutes
from antsible.routes.known_hosts  import KnownHostRoutes
from antsible.routes.environments import EnvironmentRoutes
from antsible.routes.examples     import ExampleRoutes
from antsible.routes.hosts        import HostRoutes
from antsible.routes.inventories  import InventoryRoutes
from antsible.routes.launch       import LaunchRoutes
from antsible.routes.library      import LibraryRoutes
from antsible.routes.orgs         import OrgRoutes
from antsible.routes.people       import PeopleRoutes
from antsible.routes.probes       import ProbeRoutes
from antsible.routes.projects     import ProjectRoutes
from antsible.routes.runs         import detail_view, log_view, searchable, state_view
from antsible.routes.schedules    import ScheduleRoutes
from antsible.routes.tokens       import TokenRoutes
from antsible.routes.webhooks     import MAX_BODY as HOOK_BODY, WebhookRoutes
from antsible.routes.workflows    import WorkflowRoutes
from antsible.run_history         import RunHistory
from antsible.running             import Runner
from antsible.runs                import Run, RunStore
from antsible.scheduler           import Scheduler
from antsible.search              import search
from antsible.survey_options      import SurveyOptions
from antsible.vault.store         import Vault


# =============================================================================
# Constants
# =============================================================================

WEB_DIR = Path(__file__).parent / "web"

CONTENT_TYPES = {
    ".html" : "text/html; charset=utf-8",
    ".js"   : "text/javascript; charset=utf-8",
    ".css"  : "text/css; charset=utf-8",
    ".svg"  : "image/svg+xml",
    ".woff2": "font/woff2",
    ".txt"  : "text/plain; charset=utf-8",
    ".md"   : "text/markdown; charset=utf-8",
}

# Pages name this where a fresh nonce goes; the code editor gives it to the styles it adds, and
# the policy allows styles with that nonce and no others beyond the page's own files.
NONCE_MARK = b"__CSP_NONCE__"
CSP        = "Content-Security-Policy"

# Task output is untrusted text. Only the page's own files may run or be loaded.
SECURITY_HEADERS = {
    "Content-Security-Policy"     : "default-src 'none'; script-src 'self'; style-src 'self'; "
                                    "img-src 'self'; font-src 'self'; connect-src 'self'; "
                                    "base-uri 'none'; "
                                    "form-action 'self'; frame-ancestors 'none'",
    "X-Content-Type-Options"      : "nosniff",
    "Referrer-Policy"             : "no-referrer",
    "Cache-Control"               : "no-store",
    "Cross-Origin-Opener-Policy"  : "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy"          : "camera=(), geolocation=(), microphone=()",
}

# Pages that show run data. The others hold nothing private until they call the API.
PRIVATE_PAGES = frozenset({"/", "/index.html", "/run.html", "/runs.html", "/log.html"})

# The page's own files (scripts, styles, fonts: nothing private) are kept by the browser and
# asked again each time, answered "unchanged" when they are; pages with a nonce never are.
STATIC_CACHE  = "no-cache"
# Text worth compressing, and replies too small to bother.
COMPRESSED    = ("text/", "application/json", "image/svg+xml", PROBLEM_TYPE)
COMPRESS_FROM = 1024
GZIP_LEVEL    = 5
# Compressed files kept in memory, by their tag.
MAX_ZIPPED    = 512
# Connections waiting to be taken: a browser opens six at once, and a page needs dozens of files.
ACCEPT_QUEUE  = 128

# Requests that change something in an organization: which routes answer each, and how. Each
# answer takes the routes, the person, how long ago they signed in, and the request's body.
Change  = Callable[[Any, Identity | None, float | None, dict[str, Any]], Reply]
# The answer to plain HTTP sent to the HTTPS port, written as is (not through TLS).
PLAIN_HTTP_ANSWER = (b"HTTP/1.0 400 Bad Request\r\nContent-Type: text/plain; charset=utf-8\r\n"
                     b"Connection: close\r\n\r\nThis is Antsible, which speaks HTTPS: open this "
                     b"address again starting with https:// instead of http://.\n")

# How often one person may launch runs, and write to the vault, in one organization.
LAUNCHES_PER_WINDOW     = 30
VAULT_WRITES_PER_WINDOW = 20
LIMIT_WINDOW_S          = 10 * 60
LAUNCH_ROUTES = ("/api/launch", "/api/runs/again", "/api/workflow/launch",
                 "/api/workflow-runs/resume")
VAULT_ROUTES  = ("/api/credentials/set", "/api/credentials/remove", "/api/webhooks/secret",
                 "/api/tokens/create")
# Asking Ansible (or 1Password) without a run: a selection check, a survey question's options,
# browsing 1Password. Each starts a process or uses up an outside service's allowance, so one
# person may do it only so often.
ASKS_PER_WINDOW = 40
ASK_WINDOW_S    = 5 * 60
ASK_ROUTES      = ("/api/launch/preview", "/api/survey/options", "/api/credentials/onepassword")
TOO_OFTEN     = ("That is a lot in a few minutes. Wait a little, then try again; the limit keeps "
                 "one person from running or changing too much at once.")

# Requests that change something: which routes answer each, and the access each needs, which
# tests/test_route_access.py checks against the running server:
#   person    anyone who may sign in (changes only what is theirs: preferences, own tokens)
#   view, run, edit, admin   a member with that level on the thing changed
#   approver  whoever the workflow step names
#   server    the server's administrators
CHANGES : dict[str, tuple[str, Change, str]] = {
    "/api/credentials/set"   : ("credentials", CredentialRoutes.set_secret, "edit"),
    "/api/credentials/remove": ("credentials", CredentialRoutes.remove_secret, "edit"),
    "/api/known-hosts/forget": ("known_hosts", KnownHostRoutes.forget, "admin"),
    "/api/credentials/onepassword": ("credentials", CredentialRoutes.browse_onepassword, "edit"),
    "/api/projects/sync": ("projects", ProjectRoutes.sync, "run"),
    "/api/launch"       : ("launches", LaunchRoutes.launch, "run"),
    "/api/launch/preview": ("launches", LaunchRoutes.preview, "view"),
    "/api/launch/check-vars": ("launches", LaunchRoutes.check_variables, "run"),
    "/api/fill/preview" : ("launches", LaunchRoutes.fill_preview, "view"),
    "/api/survey/options": ("launches", LaunchRoutes.survey_options, "run"),
    "/api/runs/cancel"  : ("launches", LaunchRoutes.cancel, "run"),
    "/api/runs/again"   : ("launches", LaunchRoutes.again, "run"),
    "/api/queue/next"   : ("launches", LaunchRoutes.run_next, "admin"),
    "/api/workflow/launch"      : ("workflows", WorkflowRoutes.launch, "run"),
    "/api/config/check"         : ("config_edits", ConfigEdits.check, "edit"),
    "/api/config/save"          : ("config_edits", ConfigEdits.save, "edit"),
    "/api/config/move"          : ("config_edits", ConfigEdits.move, "edit"),
    "/api/config/link"          : ("config_edits", ConfigEdits.link, "edit"),
    "/api/config/unlink"        : ("config_edits", ConfigEdits.unlink, "edit"),
    "/api/config/group"         : ("config_edits", ConfigEdits.make_group, "edit"),
    "/api/config/group/remove"  : ("config_edits", ConfigEdits.remove_group, "edit"),
    "/api/config/check-many"    : ("config_edits", ConfigEdits.check_many, "edit"),
    "/api/config/save-many"     : ("config_edits", ConfigEdits.save_many, "edit"),
    "/api/config/bulk"          : ("config_edits", ConfigEdits.bulk_change, "edit"),
    "/api/preferences/panels"   : ("preferences", Preferences.set_panels, "person"),
    "/api/preferences/accent"   : ("preferences", Preferences.set_accent, "person"),
    "/api/preferences/options"  : ("preferences", Preferences.set_options, "person"),
    "/api/runs/delete"          : ("history", RunHistory.delete, "edit"),
    "/api/runs/clear"           : ("history", RunHistory.clear, "person"),
    "/api/schedules/pause"      : ("schedules", ScheduleRoutes.set_paused, "edit"),
    "/api/schedules/preview"    : ("schedules", ScheduleRoutes.preview, "person"),
    "/api/workflow-runs/cancel" : ("workflows", WorkflowRoutes.cancel, "run"),
    "/api/workflow-runs/resume" : ("workflows", WorkflowRoutes.resume, "run"),
    "/api/workflow-runs/delete" : ("workflows", WorkflowRoutes.delete, "edit"),
    "/api/orgs/delete"          : ("org_removal", OrgRemoval.delete, "server"),
    "/api/tokens/create"        : ("token_routes", TokenRoutes.create, "view"),
    "/api/webhooks/secret"      : ("webhooks", WebhookRoutes.make_secret, "edit"),
    "/api/probes/release"       : ("probes", ProbeRoutes.release, "admin"),
    "/api/tokens/revoke"        : ("token_routes", TokenRoutes.revoke, "person"),
    "/api/approvals/decide"     : ("workflows", WorkflowRoutes.decide, "approver"),
    "/api/library/install"      : ("library", LibraryRoutes.install, "admin"),
    "/api/artifacts/delete"     : ("artifacts", ArtifactRoutes.delete, "edit"),
    "/api/artifacts/new-link"   : ("artifacts", ArtifactRoutes.new_link, "edit"),
    "/api/artifacts/make-public": ("artifacts", ArtifactRoutes.make_public, "edit"),
    "/api/inventories/sync"     : ("inventories", InventoryRoutes.sync, "run"),
    "/api/inventory/source-file/check": ("inventories", InventoryRoutes.check_source_file,
                                         "edit"),
    "/api/inventory/source-file/save" : ("inventories", InventoryRoutes.save_source_file,
                                         "edit"),
    "/api/playbook/check"       : ("projects", ProjectRoutes.check_playbook, "edit"),
    "/api/playbook/save"        : ("projects", ProjectRoutes.save_playbook, "edit"),
    "/api/playbook/readme/check": ("projects", ProjectRoutes.check_readme, "edit"),
    "/api/playbook/readme/save" : ("projects", ProjectRoutes.save_readme, "edit"),
    "/api/playbook/role-file/check": ("projects", ProjectRoutes.check_role_file, "edit"),
    "/api/playbook/role-file/save" : ("projects", ProjectRoutes.save_role_file, "edit"),
    "/api/environments/build"   : ("environments", EnvironmentRoutes.build, "admin"),
    "/api/environments/check"   : ("environments", EnvironmentRoutes.check, "admin"),
    "/api/environments/test"    : ("environments", EnvironmentRoutes.test, "admin"),
}

# Requests that read an organization's data: which routes answer each, the query values they
# take (``org`` is the organization asked about), and the access they need, which
# tests/test_route_access.py checks against the running server for every route here:
#   person  anyone who may sign in (answers only with what is theirs or theirs to see)
#   view    a member who may view the thing
#   edit    a member who may edit it
#   admin   the organization's administrators
READS: dict[str, tuple[str, str, tuple[str, ...], str]] = {
    "/api/orgs"           : ("orgs",        "organizations",   (), "person"),
    "/api/tokens"         : ("token_routes", "tokens_of",      (), "person"),
    "/api/probes"         : ("probes",      "paused_of",       ("org",), "admin"),
    "/api/webhook"        : ("webhooks",    "address_of",
                             ("org", "project", "template", "workflow"), "edit"),
    "/api/preferences"    : ("preferences", "of",              (), "person"),
    "/api/examples"       : ("examples",    "example",         ("kind",), "person"),
    "/api/config"         : ("orgs",        "config_overview", ("org",), "view"),
    "/api/config/file"    : ("orgs",        "config_file",     ("org", "path"), "view"),
    "/api/config/writable": ("config_edits", "writable",       ("org", "path"), "view"),
    "/api/config/history" : ("orgs",        "config_history",  ("org", "path"), "view"),
    "/api/config/version" : ("orgs",        "config_version",  ("org", "path", "commit"), "view"),
    "/api/activity"       : ("orgs",        "activity_of",     ("org",), "admin"),
    "/api/credentials"    : ("credentials", "credentials_of",  ("org",), "view"),
    "/api/known-hosts"    : ("known_hosts", "hosts_of",        ("org",), "view"),
    "/api/projects"       : ("projects",    "projects_of",     ("org",), "view"),
    "/api/playbook"       : ("projects",    "playbook",
                             ("org", "project", "repository", "path"), "view"),
    "/api/playbook/tags"  : ("projects",    "playbook_tags",
                             ("org", "project", "repository", "path"), "view"),
    "/api/playbook/role-file": ("projects", "role_file",
                                ("org", "project", "repository", "path", "file"), "view"),
    "/api/project"        : ("projects",    "project",         ("org", "slug"), "view"),
    "/api/project/layout" : ("projects",    "layout",
                             ("org", "slug", "repository"), "view"),
    "/api/groups"         : ("projects",    "groups_of",       ("org",), "view"),
    "/api/templates"      : ("launches",    "templates_of",    ("org",), "view"),
    "/api/schedules"      : ("schedules",   "schedules_of",    ("org",), "view"),
    "/api/inventories"    : ("inventories", "inventories_of",  ("org",), "view"),
    "/api/inventory"      : ("inventories", "inventory",       ("org", "slug"), "view"),
    "/api/inventory/files": ("inventories", "files",           ("org", "slug", "source"), "edit"),
    "/api/inventory/source-file": ("inventories", "source_file",
                                   ("org", "slug", "source"), "edit"),
    "/api/inventory/groups": ("inventories", "groups", ("org", "slug"), "edit"),
    "/api/hosts"          : ("inventories", "hosts",           ("org",), "view"),
    "/api/host"           : ("hosts",       "host",            ("org", "name"), "view"),
    "/api/library"        : ("library",     "library_of",      ("org",), "view"),
    "/api/library/search" : ("library",     "search",          ("org", "q"), "view"),
    "/api/people"         : ("people",      "people_of",       ("org",), "view"),
    "/api/workflows"      : ("workflows",   "workflows_of",    ("org",), "view"),
    "/api/workflow-runs"  : ("workflows",   "runs_of",         ("org",), "view"),
    "/api/workflow-run"   : ("workflows",   "run_of",          ("org", "run"), "view"),
    "/api/approvals"      : ("workflows",   "approvals_of",    ("org",), "view"),
    "/api/launch-of"      : ("launches",    "launch_of_run",   ("org", "run"), "view"),
    "/api/queue"          : ("launches",    "queue_of",        ("org",), "view"),
    "/api/artifacts"      : ("artifacts",   "artifacts_of",    ("org",), "view"),
    "/api/environments"   : ("environments", "environments_of", ("org",), "view"),
    "/api/environments/log": ("environments", "log_of",         ("org", "env"), "view"),
    "/api/pypi"           : ("environments", "package",         ("org", "name"), "view"),
}

DEFAULT_STATE   = "~/.local/state/antsible"
HSTS_SECONDS    = 31536000
IDLE_SECONDS    = 30
MAX_BODY_BYTES  = 65536
UPLOAD_PATH     = "/api/artifacts/upload"
# Where a public artifact's link points: /shared/<its link>.
SHARED_PATH     = "/shared/"
MAX_FACTS       = 5000
OWN_PAGE_HEADER = "X-Antsible"

LOGGER = logging.getLogger(__name__)


# =============================================================================
# Types
# =============================================================================

class NotFound(Exception):
    """The requested thing does not exist."""


# =============================================================================
# Helpers
# =============================================================================

def since(query: dict[str, str]) -> int:
    """Return the version a page already has."""
    value = query.get("since", "")
    return int(value) if value.isdigit() else 0


def static_files() -> dict[str, tuple[Path, str]]:
    """Return every file the server may send, found once so that no request names a path."""
    found = {f"/{path.relative_to(WEB_DIR).as_posix()}": (path, CONTENT_TYPES[path.suffix])
             for path in WEB_DIR.rglob("*") if path.suffix in CONTENT_TYPES}
    return {**found, "/": found["/index.html"]}


STATIC_FILES = static_files()


@functools.lru_cache(maxsize=MAX_ZIPPED)
def _zipped(body: bytes) -> bytes:
    """A page file's bytes compressed, kept while the file is unchanged (its bytes are the key)."""
    return gzip.compress(body, compresslevel=GZIP_LEVEL, mtime=0)


def tag_of(body: bytes) -> str:
    """An entity tag for a reply's bytes."""
    return f'"{hashlib.blake2b(body, digest_size=12).hexdigest()}"'


# =============================================================================
# Core Logic
# =============================================================================

class Handler(BaseHTTPRequestHandler):
    """Serves the pages and their data."""

    server: "AntsibleServer"

    # Ends connections that send nothing, so they cannot pile up.
    timeout = IDLE_SECONDS
    # Connections are kept for the next request (each reply says its length), so a page's
    # dozens of files do not each pay for a new connection and TLS handshake.
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:
        """Answer one request for a page or data."""
        url   = urllib.parse.urlsplit(self.path)
        query = dict(urllib.parse.parse_qsl(url.query))
        self._guarded(lambda: self._get(url.path, query))

    def do_POST(self) -> None:
        """Answer one request to sign in, sign out, or change settings."""
        url = urllib.parse.urlsplit(self.path)
        self._body_read = False
        self._guarded(lambda: self._post(url.path, dict(urllib.parse.parse_qsl(url.query))))
        if not self._body_read:
            # Answered without reading what was sent (refused first): the rest of it would be
            # taken for the next request, so this connection ends here.
            self.close_connection = True

    def _guarded(self, answer: Callable[[], None]) -> None:
        try:
            if not known_host(self.headers.get("Host", ""),
                              self.server.auth.settings["https"]["public_url"]):
                # A name this server does not answer to: perhaps a web page that rebound its
                # own name to this address, to reach Antsible from the person's browser.
                self._send(HTTPStatus.MISDIRECTED_REQUEST, b"unknown host\n", "text/plain")
                return
            bearer = self._bearer()
            if bearer is not None and (self.server.tokens is None
                                       or self.server.tokens.identify(bearer) is None):
                # A wrong, revoked or expired token is refused outright, also with sign-in
                # off, where an unknown caller would otherwise pass as the one person.
                self._send_reply(Reply({"error": "That API token does not work: it is wrong, "
                                                 "revoked or expired.", "code": "bad-token"},
                                       HTTPStatus.UNAUTHORIZED))
                return
            answer()
        except NotFound:
            self._send(HTTPStatus.NOT_FOUND, b"not found\n", "text/plain")
        except (BrokenPipeError, ConnectionResetError, TimeoutError, ssl.SSLError):
            LOGGER.debug("client went away")

    def _bearer(self) -> str | None:
        """An API token sent as ``Authorization: Bearer``, if any."""
        sent = self.headers.get("Authorization", "")
        return sent[7:].strip() if sent.lower().startswith("bearer ") else None

    def _who(self, info: RequestInfo) -> Identity | None:
        """Who is asking: the person an API token speaks for (scoped by it), or the signed-in
        person. A token that does not work is nobody, never the cookie's person instead."""
        bearer = self._bearer()
        if bearer is not None:
            return self.server.tokens.identify(bearer) if self.server.tokens else None
        return self.server.auth.identify(info.session_token)

    def _info(self) -> RequestInfo:
        return describe(
            peer            = self.client_address[0],
            headers         = self.headers,
            own_tls         = self.server.has_tls,
            trusted_proxies = self.server.auth.settings["https"]["trusted_proxies"],
        )

    # -- reading --------------------------------------------------------------

    def _get(self, path: str, query: dict[str, str]) -> None:
        info   = self._info()
        auth   = self.server.auth
        who    = self._who(info)
        routes = self.server.auth_routes

        if path == "/api/session":
            self._send_reply(routes.session(info, who))
        elif path == "/api/settings":
            self._send_reply(routes.get_settings(who))
        elif path == "/api/accounts":
            self._send_reply(routes.accounts(who))
        elif path == "/auth/oidc/start":
            self._send_reply(routes.oidc_start(info, query))
        elif path == "/auth/oidc/callback":
            self._send_reply(routes.oidc_callback(info, query))
        elif path in STATIC_FILES and path not in PRIVATE_PAGES:
            self._send_static(path)
        elif path.startswith(SHARED_PATH) and self.server.artifacts is not None:
            # A public artifact's link: the link itself is the permission, so no sign-in, but
            # only from the local network; elsewhere the link is as if it did not exist.
            if not on_local_network(info, self.client_address[0], self.headers,
                                    self.server.auth.settings["https"]["trusted_proxies"]):
                raise NotFound
            found = self.server.artifacts.shared(path[len(SHARED_PATH):])
            if found is None:
                raise NotFound
            self._send_file(*found)
        elif not auth.may_view(who):
            self._refuse(path)
        elif path in STATIC_FILES:
            self._send_static(path)
        else:
            self._send_data(path.strip("/").split("/"), query, who)

    def _refuse(self, path: str) -> None:
        if path in PRIVATE_PAGES:
            query = urllib.parse.urlsplit(self.path).query
            self._send_reply(Reply(status=HTTPStatus.FOUND, location=sign_in_address(path, query)))
        else:
            self._send_reply(Reply({"error": "Sign-in is required."}, HTTPStatus.UNAUTHORIZED))

    # -- changing -------------------------------------------------------------

    def _post(self, path: str, query: dict[str, str] | None = None) -> None:
        # A webhook call proves itself by its signature, not by a sign-in.
        if path.startswith("/hooks/") and self.server.webhooks is not None:
            if not self.server.webhooks.known(path[len("/hooks/"):]):
                # Nothing is read for an address that is not a hook; the connection closes, so
                # the unread body is never taken for the next request.
                self.close_connection = True
                self._send_reply(Reply({"error": "Not found."}, HTTPStatus.NOT_FOUND))
                return
            length = self.headers.get("Content-Length", "")
            if not length.isdigit() or int(length) > HOOK_BODY:
                self._send_reply(Reply({"error": "Too large."},
                                       HTTPStatus.REQUEST_ENTITY_TOO_LARGE))
                return
            raw = self.rfile.read(int(length))
            self._body_read = True
            self._send_reply(self.server.webhooks.receive(path[len("/hooks/"):], self.headers,
                                                          raw))
            return
        info = self._info()
        # A token is sent by a script, not a browser: no cookie speaks for it, so another
        # site cannot borrow it. Everything else must come from one of these pages.
        by_token = self._bearer() is not None
        # A page on another site can neither set this header nor forge the Origin.
        from_here = info.same_origin(self.headers.get("Origin"))
        if not by_token and (not from_here or not self.headers.get(OWN_PAGE_HEADER)):
            self._send_reply(Reply({"error": "Cross-site request refused.", "code": "cross-site"},
                                   HTTPStatus.FORBIDDEN))
            return
        if by_token and path not in CHANGES and path != UPLOAD_PATH:
            # Signing in, passwords and settings are for people, not tokens.
            self._send_reply(Reply({"error": "API tokens cannot do this.",
                                    "code": "not-for-tokens"}, HTTPStatus.FORBIDDEN))
            return
        who = self._who(info)
        auth = self.server.auth
        if (path in CHANGES or path == UPLOAD_PATH) and not (auth.may_view(who)
                                                             and auth.session_valid(who)):
            # A temporary password not yet changed, or access the rules no longer give. Said
            # plainly: the page shows it where the change was asked, and in a dialog.
            why = ("Change your temporary password first: nothing can be changed until it is."
                   if auth.needs_new_password(who) else
                   "Your sign-in no longer lets you change anything here (signed out, or the "
                   "access rules changed). Sign in again, then try again.")
            self._send_reply(Reply({"error": why, "sign_in_again": True},
                                   HTTPStatus.UNAUTHORIZED))
            return
        if path == UPLOAD_PATH:
            self._upload(info, query or {})
            return

        body = self._read_body()
        if body is None:
            self._send_reply(Reply({"error": "Malformed request."}, HTTPStatus.BAD_REQUEST))
            return
        if path in CHANGES:
            routes, change, _access = CHANGES[path]
            answering = getattr(self.server, routes)
            if answering is None:
                raise NotFound
            # The sign-in's age, or None for an API token.
            age = None if by_token else self.server.auth.signed_in_for(info.session_token)
            limit = self.server.limits.get(path)
            person = f"{who.method}:{who.username}" if who is not None else "the one user"
            if limit is not None and not limit.allow(f"{person}|{body.get('org', '')}"):
                self._send_reply(Reply({"error": TOO_OFTEN, "code": "too-many-requests"},
                                       HTTPStatus.TOO_MANY_REQUESTS))
                return
            reply = change(answering, who, age, body)
            if who is not None and who.scope is not None:
                self.server.orgs.activity.record(
                    who.scope.organization, f"{who.method}:{who.username}", "token.use",
                    thing=f"token:{who.scope.name}", outcome="done" if reply.status < 400
                    else "refused", detail=path)
            self._send_reply(reply)
            return
        answer = self.server.auth_routes.post(path, body, info, who)
        if answer is None:
            raise NotFound
        self._send_reply(answer)

    def _upload(self, info: RequestInfo, query: dict[str, str]) -> None:
        """An artifact's bytes, streamed to disk rather than read whole."""
        who    = self._who(info)
        length = self.headers.get("Content-Length", "")
        if self.server.artifacts is None or not self.server.auth.may_view(who):
            raise NotFound
        if not length.isdigit():
            self._send_reply(Reply({"error": "Say how long the file is."},
                                   HTTPStatus.LENGTH_REQUIRED))
            return
        # The upload may stop reading early (too large, refused): the connection ends after it.
        self._send_reply(self.server.artifacts.upload(who, query, self.rfile, int(length)))

    def _send_file(self, path: Path, name: str) -> None:
        """A kept file, as a download, streamed."""
        size = path.stat().st_size
        quoted = urllib.parse.quote(name)
        self.send_response(HTTPStatus.OK)
        for header, value in SECURITY_HEADERS.items():
            self.send_header(header, value)
        if self.server.has_tls:
            self.send_header("Strict-Transport-Security", f"max-age={HSTS_SECONDS}")
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quoted}")
        self.send_header("Content-Length", str(size))
        self.end_headers()
        with path.open("rb") as handle:
            shutil.copyfileobj(handle, self.wfile, 1024 * 1024)

    def _read_body(self) -> dict[str, Any] | None:
        length = self.headers.get("Content-Length", "")
        if not length.isdigit() or int(length) > MAX_BODY_BYTES:
            return None
        try:
            raw = self.rfile.read(int(length))
            self._body_read = True
            body = json.loads(raw)
        except (ValueError, RecursionError):
            # RecursionError: JSON nested thousands deep, which no page ever sends.
            return None
        return body if isinstance(body, dict) else None

    def log_message(self, format: str, *args: Any) -> None:
        """Send access messages to the logging system instead of stderr."""
        LOGGER.debug(format, *args)

    # -- routing --------------------------------------------------------------

    def _send_data(self, parts: list[str], query: dict[str, str], who: Identity | None) -> None:
        orgs = self.server.orgs
        org  = query.get("org", "")
        read = READS.get("/" + "/".join(parts))
        if read is not None:
            attribute, method, values, _access = read
            routes = getattr(self.server, attribute, None)
            if routes is None:
                raise NotFound
            asked = [org if name == "org" else query.get(name, "") for name in values]
            reply = getattr(routes, method)(who, *asked)
            if parts == ["api", "templates"] and reply.status == HTTPStatus.OK:
                reply = self.server.with_last_runs(reply, who, org)
            self._send_reply(reply)
            return
        match parts:
            case ["api", "runs"]:
                runs = orgs.runs_in(who, org, self.server.store.list_runs())
                # A page at a time when asked (?limit=, then ?before=<the last id> for older):
                # the list only grows.
                limit  = query.get("limit", "")
                paged  = limit.isdigit() and int(limit) > 0
                before = query.get("before", "")
                if before:
                    runs = [run for run in runs if run["id"] < before]
                more = paged and len(runs) > int(limit)
                if paged:
                    runs = runs[:int(limit)]
                if self.server.launches is not None:
                    running = [run["id"] for run in runs if run["outcome"] == "running"]
                    allowed = self.server.launches.cancellable(who, org, running)
                    runs    = [{**run, "can_cancel": run["id"] in allowed} for run in runs]
                deletable = self.server.history.can_delete(who, org, runs)
                runs = [{**run, "can_delete": run["id"] in deletable,
                         **self.server.launch_facts(run)} for run in runs]
                if self.server.launches is not None:
                    # Relaunch and Relaunch failed: finished runs of templates the person may
                    # launch, from the facts just read (no record is read again).
                    again = self.server.launches.launchable(who, org, [
                        (run["project"], run["template_slug"]) for run in runs
                        if run["outcome"] != "running" and run.get("template_slug")])
                    runs = [{**run, "can_again": (run["project"], run.get("template_slug")) in again
                             and run["outcome"] != "running"} for run in runs]
                self._send_json({"runs": runs, "more": more} if paged else runs)
            case ["api", "settings", "integrations"]:
                self._send_reply(self.server.credentials.integrations(who))
            case ["api", "settings", "template-defaults"]:
                self._send_reply(orgs.template_defaults(who))
            case ["api", "home"]:
                runs = orgs.runs_in(who, org, self.server.store.list_runs())
                # With Antsible's own version, shown quietly on Home to those signed in.
                self._send_json({**home_view(runs, self.server.store,
                                             orgs.visible_problems(who, org), time.time()),
                                 "version": f"{__version__} ({STAGE})" if STAGE else __version__})
            case ["api", "artifacts", "file"] if self.server.artifacts is not None:
                found = self.server.artifacts.file(who, org, query.get("project", ""),
                                                   query.get("name", ""), query.get("version", ""))
                if found is None:
                    raise NotFound
                self._send_file(*found)
            case ["api", "runs", run_id, *rest]:
                self._send_run_data(self._run(run_id, who), rest, query, run_id)
            case _:
                raise NotFound

    def _send_run_data(self, run: Run, parts: list[str], query: dict[str, str],
                       run_id: str = "") -> None:
        match parts:
            case ["state"]:
                self._send_state(run, query)
            case ["cells", cell_id]:
                self._send_detail(run, cell_id)
            case ["search"]:
                self._send_search(run, query.get("q", ""), query.get("regex") == "1")
            case ["lines"]:
                self._send_lines(run, query)
            case ["log"]:
                self._send_log(run, query.get("order", PLAYBOOK_ORDER))
            case ["artifacts"] if self.server.artifacts is not None:
                organization = self._place(run, run_id)["organization"] or ""
                try:
                    self._send_json(self.server.artifacts.store.run_files(organization, run_id))
                except ArtifactProblem:
                    self._send_json({"files": [], "skipped": []})
            case ["artifact"] if self.server.artifacts is not None:
                organization = self._place(run, run_id)["organization"] or ""
                try:
                    path = self.server.artifacts.store.run_file(organization, run_id,
                                                                query.get("name", ""))
                except ArtifactProblem:
                    path = None
                if path is None:
                    raise NotFound
                self._send_file(path, path.name)
            case _:
                raise NotFound

    # A run someone may not see answers exactly as a run that does not exist.
    def _run(self, run_id: str, who: Identity | None) -> Run:
        run = self.server.store.get(run_id)
        if run is None:
            raise NotFound
        place = self._place(run, run_id)
        if not self.server.orgs.may_see_run(who, place["organization"], place["project"],
                                            place["inventory"]):
            raise NotFound
        return run

    def _place(self, run: Run, run_id: str) -> dict[str, Any]:
        """Where a run belongs, as the server recorded it (see runs.place_of)."""
        with run.lock:
            run.refresh()
            start = dict(run.model.start)
        return self.server.store.place(run_id, start)

    def _send_state(self, run: Run, query: dict[str, str]) -> None:
        with run.lock:
            run.refresh()
            view = state_view(run, since(query))
        self._send_json(view)

    def _send_lines(self, run: Run, query: dict[str, str]) -> None:
        order = query.get("order", PLAYBOOK_ORDER)
        if order not in LOG_ORDERS:
            raise NotFound
        with run.lock:
            run.refresh()
            view = log_view(run.model, order, since(query))
        self._send_json(view)

    def _send_detail(self, run: Run, cell_id: str) -> None:
        with run.lock:
            run.refresh()
            view = detail_view(run.model, cell_id)
        if view is None:
            raise NotFound
        self._send_json(view)

    def _send_search(self, run: Run, text: str, regex: bool = False) -> None:
        with run.lock:
            run.refresh()
            items = searchable(run.model)
        # Matched outside the run's lock: a regular expression may take its full deadline.
        self._send_json(search(items, text, regex))

    def _send_log(self, run: Run, order: str) -> None:
        if order not in LOG_ORDERS:
            raise NotFound
        with run.lock:
            run.refresh()
            text = render(run.model, order)
        self._send(HTTPStatus.OK, text.encode("utf-8", "replace"), "text/plain; charset=utf-8")

    # -- responses ------------------------------------------------------------

    def _send_static(self, path: str) -> None:
        file, content_type = STATIC_FILES[path]
        body  = file.read_bytes()
        nonce = None
        if content_type.startswith("text/html") and NONCE_MARK in body:
            nonce = secrets.token_urlsafe(18)
            body  = body.replace(NONCE_MARK, nonce.encode("ascii"))
        if nonce is not None or path in PRIVATE_PAGES:
            # A page with a fresh nonce, or one that shows run data, is never kept.
            self._send(HTTPStatus.OK, body, content_type, nonce=nonce)
            return
        self._send(HTTPStatus.OK, body, content_type, cache=STATIC_CACHE, tag=tag_of(body))

    def _send_json(self, value: Any) -> None:
        self._send_reply(Reply(value))

    def _send_reply(self, reply: Reply) -> None:
        content = reply.body
        kind    = "application/json"
        if is_problem(content, reply.status):
            content = as_problem(content, reply.status)
            kind    = PROBLEM_TYPE
        body    = json.dumps(content, separators=(",", ":")).encode("ascii")
        headers = [("Set-Cookie", cookie) for cookie in reply.cookies]
        if reply.location is not None:
            headers.append(("Location", reply.location))
        # Data the page asks for again and again (lists while it polls) is answered "unchanged"
        # when the page names the version it has; never stored by the browser all the same.
        tagged = self.command == "GET" and reply.status == HTTPStatus.OK and not reply.cookies
        self._send(reply.status, body, kind, headers, tag=tag_of(body) if tagged else None)

    def _send(self, status: HTTPStatus, body: bytes, content_type: str,
              extra: list[tuple[str, str]] | None = None, nonce: str | None = None,
              cache: str | None = None, tag: str | None = None) -> None:
        """A reply. With ``tag``, a request naming that tag (If-None-Match) is answered 304
        with no body; ``cache`` replaces the usual Cache-Control (no-store). Text is
        compressed when the browser takes gzip."""
        if tag is not None and tag in self.headers.get("If-None-Match", ""):
            status, body = HTTPStatus.NOT_MODIFIED, b""
        elif len(body) >= COMPRESS_FROM and content_type.startswith(COMPRESSED) \
                and "gzip" in self.headers.get("Accept-Encoding", ""):
            body  = _zipped(body) if cache is not None else gzip.compress(
                body, compresslevel=GZIP_LEVEL, mtime=0)
            extra = [*(extra or []), ("Content-Encoding", "gzip")]
        self.send_response(status)
        for name, value in extra or []:
            self.send_header(name, value)
        if tag is not None:
            self.send_header("ETag", tag)
            self.send_header("Vary", "Accept-Encoding")
        if self.server.has_tls:
            self.send_header("Strict-Transport-Security", f"max-age={HSTS_SECONDS}")
        for name, value in SECURITY_HEADERS.items():
            if name == CSP and nonce is not None:
                # The code editor also sets style attributes (sizes, positions); those are
                # allowed on its pages, while <style> elements still need the nonce.
                value = value.replace("style-src 'self'", f"style-src 'self' 'nonce-{nonce}'; "
                                                          "style-src-attr 'unsafe-inline'")
            if name == "Cache-Control" and cache is not None:
                value = cache
            self.send_header(name, value)
        if status == HTTPStatus.NOT_MODIFIED:
            self.end_headers()
            return
        self.send_header("Content-Type",   content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@functools.cache
def _own_names() -> frozenset[str]:
    """This machine's own names, found once: getfqdn may ask DNS."""
    return frozenset({"localhost", socket.gethostname().lower(), socket.getfqdn().lower()})


def known_host(host: str, public_url: str) -> bool:
    """Whether a request's Host names this server: a loopback name, an IP address (as on a
    LAN), this machine's own names, or the public address in the settings. A name a web page
    rebound to this address is none of those."""
    name = urllib.parse.urlsplit(f"//{host}").hostname or ""
    if not name:
        return False
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        pass
    own = _own_names()
    public = urllib.parse.urlsplit(public_url).hostname if public_url else None
    return name.lower() in own or name.lower().endswith(".localhost") \
        or (public is not None and name.lower() == public.lower())


class AntsibleServer(ThreadingHTTPServer):
    """HTTP server that knows where the runs are."""

    daemon_threads     = True
    request_queue_size = ACCEPT_QUEUE

    def __init__(self, address: tuple[str, int], store: RunStore, auth: AuthService,
                 orgs: OrgRoutes, tls: ssl.SSLContext | None = None,
                 vault: Vault | None = None, files: ProjectFiles | None = None,
                 runner: Runner | None = None) -> None:
        super().__init__(address, Handler)
        self.store       = store
        self.auth        = auth
        self.auth_routes = AuthRoutes(auth)
        self.orgs        = orgs
        self.credentials = CredentialRoutes(orgs, vault or Vault(Path(), None))
        unused_state     = Path(DEFAULT_STATE).expanduser()
        self.projects    = ProjectRoutes(orgs, files or ProjectFiles(unused_state))
        self.launches    = (LaunchRoutes(orgs, runner, SurveyOptions(runner, runner.files,
                                                                     runner.state_dir))
                            if runner is not None else None)
        self.config_edits = ConfigEdits(orgs)
        self.known_hosts  = (KnownHostRoutes(orgs, runner.known_hosts)
                             if runner is not None else None)
        self.preferences  = Preferences(orgs.watcher.root)
        self.examples     = ExampleRoutes()
        self.people       = PeopleRoutes(orgs)
        self.artifacts    = (ArtifactRoutes(orgs, runner.artifacts, runner.files)
                             if runner is not None and runner.artifacts is not None else None)
        self.inventories  = (InventoryRoutes(orgs, InventoryStore(runner.state_dir, runner),
                                             runner.files)
                             if runner is not None else None)
        if self.inventories is not None:
            listings = self.inventories.store
            if runner is not None:
                runner.keep_inventories(listings)
            self.credentials.host_names = lambda organization: {
                host["name"] for inventory in organization.inventories.values()
                for host in listings.saved(organization.slug, inventory).get("hosts", [])}
            self.credentials.group_names = lambda organization: {
                group for inventory in organization.inventories.values()
                for group in listings.saved(organization.slug, inventory).get("groups", {})}
        self.hosts        = (HostRoutes(orgs, self.inventories, store, runner)
                             if self.inventories is not None else None)
        self.library      = LibraryRoutes(orgs, runner.library if runner is not None
                                          and runner.library is not None
                                          else Library(unused_state))
        self.environments = (EnvironmentRoutes(orgs, runner.environments, runner.files)
                             if runner is not None and runner.environments is not None else None)
        self.history      = RunHistory(orgs, store, runner)
        # API tokens, kept beside the runs' state; none without a state folder.
        self.tokens       = TokenStore(runner.state_dir) if runner is not None else None
        if self.tokens is not None:
            auth.connect_tokens(self.tokens)
        self.token_routes = TokenRoutes(orgs, self.tokens) if self.tokens is not None else None
        self.org_removal  = (OrgRemoval(orgs, store, runner, runner.state_dir)
                             if runner is not None else None)
        self.workflows   = (WorkflowRoutes(self.launches, runner.state_dir)
                            if self.launches is not None and runner is not None else None)
        self.webhooks    = (WebhookRoutes(self.launches, self.workflows, self.credentials.vault,
                                          runner.state_dir)
                            if self.launches is not None and runner is not None else None)
        if runner is not None and getattr(runner, "notifier", None) is not None \
                and self.workflows is not None:
            wire(runner.notifier, runner, self.workflows.engine, orgs)
        # Built here, started by serve(), so that tests making a server start no thread.
        self.scheduler   = (Scheduler(self.launches, self.workflows, runner.state_dir)
                            if self.launches is not None and self.workflows is not None
                            and runner is not None else None)
        if self.scheduler is not None and self.inventories is not None:
            self.scheduler.inventories = self.inventories.store
        self.schedules   = (ScheduleRoutes(self.scheduler, self.config_edits)
                            if self.scheduler is not None else None)
        # Values that match secrets are refused and counted; a few pause the person.
        self.guard: ProbeGuard | None = None
        if runner is not None:
            self.guard = ProbeGuard(runner.state_dir, orgs.activity)
            if self.launches is not None:
                self.launches.guard = self.guard
            self.config_edits.guard = self.guard
            guard = self.guard
            runner.on_probe = lambda organization, person: guard.record(organization, person,
                                                                        "a run")
            self.config_edits.org_secrets = lambda slug: runner.secret_values(
                slug, list(getattr(orgs.watcher.config.organizations.get(slug), "credentials", {})))
        self.probes = ProbeRoutes(orgs, self.guard) if self.guard is not None else None
        # Each run's launch record, read once (it never changes): who, project and template.
        self._facts: dict[str, tuple[str, str, str] | None] = {}
        self.has_tls     = tls is not None
        launches, writes = (RateLimit(LAUNCHES_PER_WINDOW, LIMIT_WINDOW_S),
                            RateLimit(VAULT_WRITES_PER_WINDOW, LIMIT_WINDOW_S))
        asks = RateLimit(ASKS_PER_WINDOW, ASK_WINDOW_S)
        self.limits = {**dict.fromkeys(LAUNCH_ROUTES, launches),
                       **dict.fromkeys(VAULT_ROUTES, writes), **dict.fromkeys(ASK_ROUTES, asks)}
        if tls is not None:
            # The handshake happens in each connection's own thread, so that a client that
            # stalls cannot hold up everyone else.
            self.socket = tls.wrap_socket(self.socket, server_side=True,
                                          do_handshake_on_connect=False)

    def handle_error(self, request: Any, client_address: Any) -> None:
        """A connection that failed before it made a request. Plain HTTP sent to the HTTPS
        port is told to use https://, in plain text the browser can show; clients that went
        away or spoke TLS wrongly are noted quietly, never as a traceback."""
        error = sys.exc_info()[1]
        if isinstance(error, ssl.SSLError) and getattr(error, "reason", "") == "HTTP_REQUEST":
            with contextlib.suppress(OSError):
                os.write(request.fileno(), PLAIN_HTTP_ANSWER)
            return
        if isinstance(error, (ssl.SSLError, ConnectionError, TimeoutError)):
            LOGGER.debug("a connection from %s failed: %s", client_address[0], error)
            return
        super().handle_error(request, client_address)

    def with_last_runs(self, reply: Reply, who: Identity | None, org: str) -> Reply:
        """The templates list with each template's latest run (id, when, how it went), so the
        Launch table needs no list of runs."""
        latest: dict[tuple[str, str], dict[str, Any]] = {}
        for run in self.orgs.runs_in(who, org, self.store.list_runs()):
            facts = self.launch_facts(run)
            key = (run.get("project") or "", facts.get("template_slug") or "")
            if key[1] and key not in latest:
                latest[key] = {"id": run["id"], "started": run.get("started"),
                               "ended": run.get("ended"), "outcome": run.get("outcome"),
                               "trouble": run.get("trouble")}
        return Reply([{**template, "last_run": latest.get((template["project"], template["slug"]))}
                      for template in reply.body], reply.status)

    def launch_facts(self, run: dict[str, Any]) -> dict[str, Any]:
        """Who launched a run, its template and inventory, from its launch record (none for a
        run Antsible did not start). The record is read once; the names come from the config
        as it is now, so a renamed template shows its new name."""
        organization = run.get("organization")
        if run.get("read_inventory"):
            # An inventory's read: who read it, and which inventory.
            return {"launched_by": run.get("read_by"), "template": None,
                    "inventory": run.get("inventory_name") or run["read_inventory"]}
        if run["id"] in self._facts:
            made = self._facts[run["id"]]
        else:
            record = (self.launches.runner.record(organization, run["id"])
                      if self.launches is not None and organization else None)
            made   = (record.who, record.project, record.template) if record is not None else None
            if len(self._facts) > MAX_FACTS:
                # The oldest half goes, rather than all of it at once.
                for key in list(self._facts)[:MAX_FACTS // 2]:
                    del self._facts[key]
            self._facts[run["id"]] = made
        if made is None:
            return {"launched_by": run.get("started_by"), "template": None, "inventory": None}
        who, project_slug, template_slug = made
        config   = self.orgs.watcher.config.organizations.get(organization or "")
        project  = config.projects.get(project_slug) if config else None
        template = project.templates.get(template_slug) if project else None
        return {"launched_by": who, "template": template.name if template else template_slug,
                "template_slug": template_slug,
                "inventory": (", ".join(template.inventories) or template.inventory)
                             if template else None}
