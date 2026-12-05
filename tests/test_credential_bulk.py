"""One credential given to (or taken from) many templates at once: only the credentials key of
each file changes, workflows reach the templates their steps run, and only files the person may
edit are offered."""

# =============================================================================
# Imports
# =============================================================================

from http    import HTTPStatus
from pathlib import Path
from typing  import Any

import pytest

from antsible.activity        import ActivityLog
from antsible.auth.identity   import Identity
from antsible.config.edits    import ConfigEdits, fingerprint
from antsible.config.key_edit import with_list
from antsible.config.watcher  import ConfigWatcher
from antsible.routes.orgs     import OrgRoutes

from test_config      import write
from test_routes_orgs import FakeAuth


# =============================================================================
# Constants
# =============================================================================

ORG = """\
name: Web
members: [pam:editor]
grants:
  - to: pam:editor
    can: edit
    on: project:Site
  - to: pam:editor
    can: use
    on: credential:ssh
"""

CREDENTIALS = "credentials:\n  api:\n    kind: token\n  ssh:\n    kind: token\n"

DEPLOY = """\
name: Deploy
# The site's own play.
playbook: site.yml
inventory: inventory.ini
forks: 5
"""

HAS_API = "name: Check\nplaybook: site.yml\ninventory: inventory.ini\ncredentials: [api]\n"

WORKFLOW = "name: Release\nsteps:\n  one: { run: deploy }\n  two: { run: check, after: one }\n"

SITE  = "orgs/web/projects/site"
OTHER = "orgs/web/projects/other"

EDITOR = Identity("pam", "editor")


# =============================================================================
# Helpers
# =============================================================================

@pytest.fixture
def edits(tmp_path: Path) -> ConfigEdits:
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", ORG)
    write(root, "orgs/web/credentials.yml", CREDENTIALS)
    for place, name in ((SITE, "Site"), (OTHER, "Other")):
        write(root, f"{place}/project.yml", f"name: {name}\nrepository: {{ path: /srv }}\n")
    write(root, f"{SITE}/templates/deploy.yml", DEPLOY)
    write(root, f"{SITE}/templates/check.yml", HAS_API)
    write(root, f"{SITE}/workflows/release.yml", WORKFLOW)
    write(root, f"{OTHER}/templates/far.yml", DEPLOY)
    watcher = ConfigWatcher(root)
    assert watcher.config.problems == []
    auth: Any = FakeAuth()
    return ConfigEdits(OrgRoutes(watcher, ActivityLog(tmp_path / "state"), auth))


def change(edits: ConfigEdits, items: list[dict[str, str]], credential: str = "ssh",
           add: bool = True) -> Any:
    return edits.credential_change(EDITOR, None, {"org": "web", "credential": credential,
                                                  "add": add, "items": items})


# =============================================================================
# Tests
# =============================================================================

def test_only_the_credentials_key_changes() -> None:
    added = with_list(DEPLOY, "credentials", ["ssh"], after=("inventory",))
    assert added == DEPLOY.replace("inventory.ini\n", "inventory.ini\ncredentials:\n  - ssh\n")
    kept = "name: A\ncredentials:\n  - api\n  - ssh\n# about forks\n\nforks: 5\n"
    assert with_list(kept, "credentials", ["api"]) == \
        "name: A\ncredentials:\n  - api\n# about forks\n\nforks: 5\n"
    assert with_list(kept, "credentials", []) == "name: A\n# about forks\n\nforks: 5\n"
    assert with_list("name: A\ncredentials: [x]\n", "credentials", ["x", "y z"]) == \
        "name: A\ncredentials:\n  - x\n  - \"y z\"\n"
    with pytest.raises(ValueError, match="one line"):
        with_list("{name: A}\n", "credentials", ["x"])


def test_a_workflow_reaches_the_templates_its_steps_run(edits: ConfigEdits) -> None:
    reply = change(edits, [{"kind": "workflow", "project": "site", "slug": "release"},
                           {"kind": "template", "project": "site", "slug": "deploy"}])
    assert reply.status == HTTPStatus.OK
    body = reply.body
    assert sorted(item["name"] for item in body["changed"]) == ["Check", "Deploy"]
    # Deploy was ticked itself; Check came only through the workflow.
    assert {item["name"]: item["via"] for item in body["changed"]} == \
        {"Deploy": [], "Check": ["Release"]}
    texts = {item["path"]: item["text"] for item in body["files"]}
    assert texts[f"{SITE}/templates/deploy.yml"].startswith(
        "name: Deploy\n# The site's own play.\n")
    assert "credentials:\n  - api\n  - ssh\n" in texts[f"{SITE}/templates/check.yml"]
    # Nothing is written until the review saves it, and then it loads.
    assert "ssh" not in (edits.root / SITE / "templates/deploy.yml").read_text()
    files = [{**item, "base": fingerprint((edits.root / item["path"]).read_text())}
             for item in body["files"]]
    saved = edits.save_many(EDITOR, 60.0, {"org": "web", "files": files})
    assert saved.status == HTTPStatus.OK, saved.body
    templates = edits.orgs.watcher.config.organizations["web"].projects["site"].templates
    assert templates["deploy"].credentials == ("ssh",)
    assert templates["check"].credentials == ("api", "ssh")


def test_taking_a_credential_away_and_what_is_left_alone(edits: ConfigEdits) -> None:
    body = change(edits, [{"kind": "template", "project": "site", "slug": "check"},
                          {"kind": "template", "project": "site", "slug": "deploy"},
                          {"kind": "template", "project": "other", "slug": "far"},
                          {"kind": "template", "project": "site", "slug": "gone"}],
                  credential="api", add=False).body
    assert [item["path"] for item in body["files"]] == [f"{SITE}/templates/check.yml"]
    assert "credentials" not in body["files"][0]["text"]
    assert body["unchanged"] == ["Deploy"]
    assert body["refused"] == [{"name": "Deploy", "error": "not yours to change"}]
    assert body["missing"] == ["gone"]


def test_only_a_credential_of_the_organization(edits: ConfigEdits) -> None:
    reply = change(edits, [{"kind": "template", "project": "site", "slug": "deploy"}],
                   credential="nope")
    assert reply.status == HTTPStatus.UNPROCESSABLE_ENTITY
    assert change(edits, []).status == HTTPStatus.UNPROCESSABLE_ENTITY
    # One the person may not use is refused before anything is shown.
    refused = change(edits, [{"kind": "template", "project": "site", "slug": "deploy"}],
                     credential="api")
    assert refused.status == HTTPStatus.FORBIDDEN
