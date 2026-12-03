"""Launch webhooks: an address and secret per template or workflow, kept out of its file; a call
launches only with the right signature, about the right branch, and not twice in a moment."""

# =============================================================================
# Imports
# =============================================================================

import hashlib
import hmac
import json

from http    import HTTPStatus
from pathlib import Path
from typing  import Any

import pytest

from antsible.activity        import ActivityLog
from antsible.auth.identity   import Identity
from antsible.config.watcher  import ConfigWatcher
from antsible.routes.launch   import LaunchRoutes
from antsible.routes.orgs     import OrgRoutes
from antsible.projects        import ProjectFiles
from antsible.running         import Runner
from antsible.vault.store     import Vault
from antsible.routes.webhooks import WebhookRoutes, branch_of, signed

from test_config     import write
from test_routes_orgs import FakeAuth


# =============================================================================
# Constants
# =============================================================================

SAM  = Identity("pam", "sam")
BODY = {"org": "web", "project": "site", "template": "deploy"}
PUSH = json.dumps({"ref": "refs/heads/main"}).encode()


# =============================================================================
# Helpers
# =============================================================================

class FakeVault:
    """Holds secrets in memory, as the vault would."""

    is_open = True

    def __init__(self) -> None:
        self.kept: dict[str, dict[str, str]] = {}

    def of(self, _organization: str) -> "FakeVault":
        return self

    def put(self, name: str, _kind: str, values: dict[str, str], _who: str) -> None:
        self.kept[name] = values

    def remove(self, name: str) -> bool:
        return self.kept.pop(name, None) is not None

    def reveal(self, name: str) -> dict[str, bytearray] | None:
        found = self.kept.get(name)
        return {key: bytearray(value.encode()) for key, value in found.items()} if found else None


class Headers(dict[str, str]):
    pass


@pytest.fixture
def hooks(tmp_path: Path) -> WebhookRoutes:
    site = tmp_path / "site"
    write(site, "site.yml", "- hosts: all\n  tasks: []\n")
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", "name: Web\nmembers: [pam:sam]\n"
                                    "grants:\n  - { to: pam:sam, can: edit, on: all }\n")
    write(root, "orgs/web/projects/site/project.yml",
          f"name: Site\nrepository: {{ path: {site} }}\n")
    write(root, "orgs/web/projects/site/templates/deploy.yml",
          "name: Deploy\nplaybook: site.yml\ninventory: inventory.ini\n"
          "webhook: { provider: github, branch: main }\n")
    watcher = ConfigWatcher(root)
    assert watcher.config.problems == []
    auth: Any = FakeAuth(require_sign_in=False)
    orgs   = OrgRoutes(watcher, ActivityLog(tmp_path / "state"), auth)
    runner = Runner(tmp_path / "runs", tmp_path / "state", Vault(tmp_path / "state", None),
                    ProjectFiles(tmp_path / "state"), lambda _: {})
    vault: Any = FakeVault()
    return WebhookRoutes(LaunchRoutes(orgs, runner), None, vault, tmp_path / "state")


def github(secret: str, body: bytes, delivery: str = "") -> Headers:
    digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return Headers({"X-Hub-Signature-256": f"sha256={digest}",
                    **({"X-GitHub-Delivery": delivery} if delivery else {})})


# =============================================================================
# Tests
# =============================================================================

def test_each_provider_signs_its_own_way() -> None:
    body, secret = b'{"ref": "refs/heads/main"}', b"s3cret-value"
    digest = hmac.new(secret, body, hashlib.sha256).hexdigest()
    assert signed("github", secret, {"X-Hub-Signature-256": f"sha256={digest}"}, body)
    assert not signed("github", secret, {"X-Hub-Signature-256": "sha256=00"}, body)
    assert signed("gitea", secret, {"X-Gitea-Signature": digest}, body)
    assert signed("forgejo", secret, {"X-Forgejo-Signature": digest}, body)
    assert signed("gitlab", secret, {"X-Gitlab-Token": "s3cret-value"}, body)
    assert not signed("gitlab", secret, {"X-Gitlab-Token": "s3cret"}, body)
    assert signed("plain", secret, {"X-Antsible-Signature": f"sha256={digest}"}, body)
    assert branch_of(body) == "main" and branch_of(b'{"ref": "refs/tags/v1"}') is None
    # A header with characters outside ASCII is a wrong signature, not an error.
    assert not signed("github", secret, {"X-Hub-Signature-256": "sha256=é"}, body)
    assert not signed("gitlab", secret, {"X-Gitlab-Token": "s3cret-valué"}, body)


def test_a_signed_push_to_the_branch_launches_once(hooks: WebhookRoutes, monkeypatch: Any) -> None:
    launched: list[Any] = []
    monkeypatch.setattr(hooks.launches.runner, "launch",
                        lambda launch: launched.append(launch) or "r1")
    made = hooks.make_secret(SAM, 1, BODY)
    assert made.status == HTTPStatus.OK
    hook, secret = made.body["address"].removeprefix("/hooks/"), made.body["secret"]
    assert secret not in json.dumps(hooks._hooks("web"))

    assert hooks.receive(hook, Headers(), PUSH).status == HTTPStatus.NOT_FOUND
    other = json.dumps({"ref": "refs/heads/dev"}).encode()
    assert hooks.receive(hook, github(secret, other), other).body["said"].startswith("Not about")
    reply = hooks.receive(hook, github(secret, PUSH, "delivery-1"), PUSH)
    assert reply.status == HTTPStatus.ACCEPTED and reply.body["run"] == "r1"
    assert launched[0].who == "webhook:github"
    # A new delivery a moment later waits its turn; the same delivery again is a replay.
    assert hooks.receive(hook, github(secret, PUSH, "delivery-2"), PUSH).status \
        == HTTPStatus.TOO_MANY_REQUESTS
    assert hooks.receive(hook, github(secret, PUSH, "delivery-1"), PUSH).status \
        == HTTPStatus.CONFLICT
    assert len(launched) == 1


def test_a_call_without_a_delivery_id_is_known_by_its_body(hooks: WebhookRoutes,
                                                          monkeypatch: Any) -> None:
    monkeypatch.setattr(hooks.launches.runner, "launch", lambda launch: "r1")
    made = hooks.make_secret(SAM, 1, BODY).body
    hook = made["address"].removeprefix("/hooks/")
    assert hooks.receive(hook, github(made["secret"], PUSH), PUSH).status == HTTPStatus.ACCEPTED
    hooks._last.clear()
    assert hooks.receive(hook, github(made["secret"], PUSH), PUSH).status == HTTPStatus.CONFLICT
    assert hooks.known(hook) and not hooks.known("x" * 30) and not hooks.known("../etc")


def test_a_new_secret_retires_the_old_address(hooks: WebhookRoutes) -> None:
    first = hooks.make_secret(SAM, 1, BODY).body
    second = hooks.make_secret(SAM, 1, BODY).body
    old = first["address"].removeprefix("/hooks/")
    assert hooks.receive(old, github(first["secret"], PUSH), PUSH).status == HTTPStatus.NOT_FOUND
    assert first["address"] != second["address"]
    assert hooks.address_of(SAM, "web", "site", "deploy", "").body["address"] == second["address"]
