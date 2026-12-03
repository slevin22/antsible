"""Launching a template or workflow by webhook. Its file says who sends it (``webhook:
{ provider: github, branch: main }``); Antsible keeps its address (/hooks/<id>) and secret, the
secret in the organization's vault, never in a file. A call launches only when its signature
(GitHub, Gitea, Forgejo, a plain HMAC) or token (GitLab) is right and it is about the branch,
with the template's or workflow's defaults; at most one launch per hook every few seconds.
Every call that launches, or is refused for a reason worth knowing, is in the activity log."""

# =============================================================================
# Imports
# =============================================================================

import fnmatch
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time

from http    import HTTPStatus
from pathlib import Path
from typing  import Any

from ansible_log_viewer.access           import Thing
from ansible_log_viewer.activity         import who
from ansible_log_viewer.auth.identity    import Identity
from ansible_log_viewer.auth_routes      import Reply, problem
from ansible_log_viewer.config.model     import Organization, Project
from ansible_log_viewer.config.survey    import answers_problem, with_defaults
from ansible_log_viewer.key_routes       import RECENT_SIGN_IN_SECONDS
from ansible_log_viewer.launch_routes    import LaunchRoutes, launch_values, thing_of
from ansible_log_viewer.org_routes       import NOT_FOUND
from ansible_log_viewer.running          import Launch, LaunchRefused
from ansible_log_viewer.vault.store      import Vault, VaultClosed


# =============================================================================
# Constants
# =============================================================================

ORGS_FOLDER  = "orgs"
HOOKS_FILE   = "webhooks.json"
HOOK_ID      = re.compile(r"^[A-Za-z0-9_-]{20,64}$")
MAX_BODY     = 1024 * 1024
QUIET_S      = 5
SIGN_IN_AGAIN = "Sign in again to make a webhook secret; your sign-in is more than 15 minutes old."


# =============================================================================
# Helpers
# =============================================================================

def _secret_name(hook: str) -> str:
    return f"webhook:{hook}"


def _hmac(secret: bytes, body: bytes) -> str:
    return hmac.new(secret, body, hashlib.sha256).hexdigest()


def signed(provider: str, secret: bytes, headers: Any, body: bytes) -> bool:
    """Whether a call carries the right signature (or, for GitLab, token) for its provider."""
    wanted = _hmac(secret, body)
    if provider == "gitlab":
        given = headers.get("X-Gitlab-Token", "")
        return hmac.compare_digest(given.encode("utf-8"), bytes(secret))
    if provider in ("gitea", "forgejo"):
        given = headers.get("X-Forgejo-Signature" if provider == "forgejo" else "X-Gitea-Signature",
                            "") or headers.get("X-Gitea-Signature", "")
        return hmac.compare_digest(given.strip().lower(), wanted)
    header = "X-Hub-Signature-256" if provider == "github" else "X-Antsible-Signature"
    given = headers.get(header, "").strip().lower()
    return hmac.compare_digest(given, f"sha256={wanted}")


def branch_of(body: bytes) -> str | None:
    """The branch a push is about (``ref: refs/heads/<branch>``), or None when it names none."""
    try:
        ref = json.loads(body or b"{}").get("ref", "")
    except (ValueError, AttributeError):
        return None
    if not isinstance(ref, str) or not ref.startswith("refs/heads/"):
        return None
    return ref.removeprefix("refs/heads/")


# =============================================================================
# Core logic
# =============================================================================

class WebhookRoutes:
    """Gives out webhook addresses and launches from the calls that come to them."""

    def __init__(self, launches: LaunchRoutes, workflows: Any, vault: Vault,
                 state_dir: Path) -> None:
        self.launches  = launches
        self.workflows = workflows
        self.orgs      = launches.orgs
        self.vault     = vault
        self._state    = state_dir / ORGS_FOLDER
        self._lock     = threading.Lock()
        self._last: dict[str, float] = {}

    # -- the hooks each organization has ----------------------------------------

    def _hooks(self, organization: str) -> dict[str, str]:
        """Each target ("template:project/slug" or "workflow:project/slug") and its hook id."""
        try:
            found = json.loads((self._state / organization / HOOKS_FILE).read_text())
        except (OSError, ValueError):
            return {}
        return found if isinstance(found, dict) else {}

    def _save(self, organization: str, hooks: dict[str, str]) -> None:
        folder = self._state / organization
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        temporary = folder / f"{HOOKS_FILE}.tmp"
        temporary.write_text(json.dumps(hooks))
        os.chmod(temporary, 0o600)
        os.replace(temporary, folder / HOOKS_FILE)

    def _find(self, hook: str) -> tuple[Organization, str] | None:
        """The organization and target a hook id belongs to."""
        for organization in self.orgs.watcher.config.organizations.values():
            for target, known in self._hooks(organization.slug).items():
                if hmac.compare_digest(known, hook):
                    return organization, target
        return None

    def _target(self, organization: Organization, target: str) -> tuple[Project, Any] | None:
        kind, _, place = target.partition(":")
        project_slug, _, slug = place.partition("/")
        project = organization.projects.get(project_slug)
        if project is None:
            return None
        found = (project.workflows if kind == "workflow" else project.templates).get(slug)
        return (project, found) if found is not None else None

    def _editable(self, person: Identity | None, body: dict[str, Any],
                  ) -> tuple[Organization, Project, Any, str] | Reply:
        organization = self.launches.organization_for(person, body.get("org"))
        kind = "workflow" if body.get("workflow") else "template"
        if organization is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        target = f"{kind}:{body.get('project', '')}/{body.get(kind, '')}"
        found  = self._target(organization, target)
        if found is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        project, thing = found
        place = thing_of(project, thing) if kind == "template" else \
            Thing("workflow", thing.name, project=project.name)
        if not (self.orgs.is_admin(person)
                or self.orgs.allows(organization, person, "config.edit", place)):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        return organization, project, thing, target

    def address_of(self, person: Identity | None, slug: str, project: str, template: str,
                   workflow: str) -> Reply:
        """Whether a template or workflow has a webhook address yet, for its editors."""
        found = self._editable(person, {"org": slug, "project": project, "template": template,
                                        "workflow": workflow})
        if isinstance(found, Reply):
            return found
        organization, _, thing, target = found
        hook = self._hooks(organization.slug).get(target)
        return Reply({"configured": thing.webhook, "address": f"/hooks/{hook}" if hook else None})

    def make_secret(self, person: Identity | None, signed_in_for: float | None,
                    body: dict[str, Any]) -> Reply:
        """A new address and secret for a template or workflow; both shown only now, and any
        older ones stop working."""
        found = self._editable(person, body)
        if isinstance(found, Reply):
            return found
        organization, _, thing, target = found
        if self.orgs.requires_sign_in(person) and (
                signed_in_for is None or signed_in_for > RECENT_SIGN_IN_SECONDS):
            return Reply({"error": SIGN_IN_AGAIN, "sign_in_again": True}, HTTPStatus.FORBIDDEN)
        if not self.vault.is_open:
            return problem("The vault has no master key, so a webhook secret cannot be kept.",
                           HTTPStatus.CONFLICT)
        hook, secret = secrets.token_urlsafe(24), secrets.token_urlsafe(32)
        with self._lock:
            hooks = self._hooks(organization.slug)
            old = hooks.get(target)
            hooks[target] = hook
            try:
                self.vault.of(organization.slug).put(_secret_name(hook), "token",
                                                     {"token": secret}, who(person))
            except VaultClosed:
                return problem("The vault is closed.", HTTPStatus.CONFLICT)
            self._save(organization.slug, hooks)
            if old:
                self.vault.of(organization.slug).remove(_secret_name(old))
        self.orgs.activity.record(organization.slug, who(person), "webhook.secret",
                                  thing=target, detail="new address and secret")
        return Reply({"address": f"/hooks/{hook}", "secret": secret,
                      "provider": thing.webhook.get("provider", "")})

    # -- calls --------------------------------------------------------------------

    def receive(self, hook: str, headers: Any, body: bytes) -> Reply:
        """A call to a webhook address."""
        if not HOOK_ID.match(hook) or len(body) > MAX_BODY:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        found = self._find(hook)
        if found is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        organization, target = found
        located = self._target(organization, target)
        if located is None or not located[1].webhook or not self.vault.is_open:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        project, thing = located
        settings = thing.webhook
        try:
            kept = self.vault.of(organization.slug).reveal(_secret_name(hook))
        except VaultClosed:
            kept = None
        if not kept:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        try:
            right = signed(settings["provider"], bytes(kept.get("token", b"")), headers, body)
        finally:
            for value in kept.values():
                value[:] = bytes(len(value))
        actor = f"webhook:{settings['provider']}"
        if not right:
            self.orgs.activity.record(organization.slug, actor, "refused", thing=target,
                                      detail="the signature was wrong")
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        if headers.get("X-GitHub-Event") == "ping":
            return Reply({"said": "Antsible is listening."})
        wanted = settings.get("branch")
        if wanted:
            branch = branch_of(body)
            if branch is None or not fnmatch.fnmatchcase(branch, wanted):
                return Reply({"said": f"Not about {wanted}; nothing launched."})
        with self._lock:
            now = time.monotonic()
            if now - self._last.get(hook, -QUIET_S) < QUIET_S:
                return problem("Launched a moment ago; try again in a few seconds.",
                               HTTPStatus.TOO_MANY_REQUESTS)
            self._last[hook] = now
        try:
            run = self._launch(organization, project, thing, target, actor, hook)
        except LaunchRefused as refused:
            self.orgs.activity.record(organization.slug, actor, "webhook.refused", thing=target,
                                      outcome="problems", detail=str(refused)[:300])
            return problem(str(refused), HTTPStatus.UNPROCESSABLE_ENTITY)
        self.orgs.activity.record(organization.slug, actor, "webhook.launch", thing=target,
                                  detail=f"run {run}")
        return Reply({"run": run}, HTTPStatus.ACCEPTED)

    def _launch(self, organization: Organization, project: Project, thing: Any, target: str,
                actor: str, hook: str) -> str:
        if target.startswith("workflow:"):
            if self.workflows is None:
                raise LaunchRefused("Workflows cannot run on this server.")
            answers = with_defaults(thing.survey, {})
            wrong   = answers_problem(thing.survey, answers)
            if wrong:
                raise LaunchRefused(f"It needs answers a webhook cannot give: {wrong}")
            return str(self.workflows.engine.start(organization.slug, project, thing, actor,
                                                   answers, {}, ""))
        values = launch_values(thing, None)
        if isinstance(values, str):
            raise LaunchRefused(values)
        split = self.launches.check_answers(organization, project, thing, {})
        if isinstance(split, str):
            raise LaunchRefused(f"It needs answers a webhook cannot give: {split}")
        kept, secret_answers = split
        return self.launches.runner.launch(Launch(
            organization.slug, project, thing, actor, values["limit"], tuple(values["tags"]),
            tuple(values["skip_tags"]), values["check"], values["diff"], values["verbosity"],
            values["vars"], kept, secret_answers, "", {"webhook": hook[:8]}))


__all__ = ["WebhookRoutes", "branch_of", "signed"]
