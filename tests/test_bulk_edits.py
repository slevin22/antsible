"""One setting changed on many templates at once (a credential given, tags added, forks set…):
only that key of each file changes, workflows reach the templates their steps run, and only
files the person may edit are offered."""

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
from antsible.config.key_edit import with_list, with_scalar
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
  - to: pam:editor
    can: use
    on: inventory:Prod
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
    write(root, "orgs/web/inventories/prod/inventory.yml", "name: Prod\n")
    write(root, "orgs/web/inventories/staging/inventory.yml", "name: Staging\n")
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
    return setting(edits, items, "credentials", "add" if add else "remove", credential)


def setting(edits: ConfigEdits, items: list[dict[str, str]], key: str, action: str,
            value: Any = None, person: Identity = EDITOR) -> Any:
    return edits.bulk_change(person, None, {"org": "web", "items": items, "key": key,
                                            "action": action, "value": value})


def texts(reply: Any) -> dict[str, str]:
    return {item["path"].rsplit("/", 1)[1]: item["text"] for item in reply.body["files"]}


DEPLOY_ONLY = [{"kind": "template", "project": "site", "slug": "deploy"}]
BOTH        = [*DEPLOY_ONLY, {"kind": "template", "project": "site", "slug": "check"}]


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


def test_one_value_set_or_taken_out_and_the_rest_left_alone() -> None:
    assert with_scalar(DEPLOY, "forks", 20) == DEPLOY.replace("forks: 5", "forks: 20")
    assert with_scalar(DEPLOY, "forks", None) == DEPLOY.replace("forks: 5\n", "")
    assert with_scalar(DEPLOY, "forks", None, after=("name",)) == DEPLOY.replace("forks: 5\n", "")
    # A new key goes after the first of ``after`` the file has; flags are true or false.
    assert with_scalar(DEPLOY, "become", True, after=("nope", "playbook")) == DEPLOY.replace(
        "playbook: site.yml\n", "playbook: site.yml\nbecome: true\n")
    assert with_scalar("name: A\n", "check", False) == "name: A\ncheck: false\n"
    assert with_scalar("name: A", "forks", 3) == "name: A\nforks: 3\n"
    assert with_scalar("name: A\n", "forks", None) == "name: A\n"
    # Text is quoted when plain would read back as something else.
    assert with_scalar("name: A\n", "inventory", "hosts/prod.ini") == \
        "name: A\ninventory: hosts/prod.ini\n"
    assert with_scalar("name: A\n", "inventory", "/srv/hosts") == \
        'name: A\ninventory: "/srv/hosts"\n'
    assert with_scalar("name: A\n", "strategy", "yes") == 'name: A\nstrategy: "yes"\n'
    assert with_scalar("name: A\n", "inventory", "123") == 'name: A\ninventory: "123"\n'
    # A value with a comment after it, or a list, is replaced whole; neighbours stay.
    assert with_scalar("a: 1\n# note\nforks: 5\nb: 2\n", "forks", 6) == \
        "a: 1\n# note\nforks: 6\nb: 2\n"
    with pytest.raises(ValueError, match="one line"):
        with_scalar("{name: A}\n", "forks", 2)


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
    # A template the person may not even view is not named: it is answered as not found.
    assert body["refused"] == []
    assert body["missing"] == ["far", "gone"]


def test_what_may_be_seen_but_not_changed_is_refused_and_the_rest_is_not_named(
        edits: ConfigEdits) -> None:
    far = [{"kind": "template", "project": "other", "slug": "far"}]
    assert change(edits, far).body["missing"] == ["far"]
    rival = [{"kind": "workflow", "project": "other", "slug": "release"}]
    (edits.root / f"{OTHER}/workflows").mkdir()
    (edits.root / f"{OTHER}/workflows/release.yml").write_text(
        "name: Release\nsteps:\n  one: { run: far }\n")
    edits.orgs.watcher.check()
    hidden = change(edits, rival).body
    assert hidden == {"files": [], "changed": [], "unchanged": [], "refused": [],
                      "missing": ["release"]}
    org = edits.root / "orgs/web/org.yml"
    org.write_text(ORG + "  - to: pam:editor\n    can: view\n    on: project:Other\n")
    edits.orgs.watcher.check()
    seen = change(edits, [*far, *rival]).body
    assert seen["refused"] == [{"name": "Deploy", "error": "not yours to change"}]
    assert seen["missing"] == []


def test_a_file_changed_after_the_bulk_change_is_not_written_back(edits: ConfigEdits) -> None:
    reply = change(edits, DEPLOY_ONLY)
    file  = reply.body["files"][0]
    assert file["base"] == fingerprint(DEPLOY)
    path = edits.root / file["path"]
    path.write_text(DEPLOY.replace("forks: 5", "forks: 9"))
    saved = edits.save_many(EDITOR, None, {"files": [file]})
    assert saved.status == HTTPStatus.CONFLICT
    assert "forks: 9" in path.read_text()


def test_only_a_credential_of_the_organization(edits: ConfigEdits) -> None:
    reply = change(edits, [{"kind": "template", "project": "site", "slug": "deploy"}],
                   credential="nope")
    assert reply.status == HTTPStatus.UNPROCESSABLE_ENTITY
    assert change(edits, []).status == HTTPStatus.UNPROCESSABLE_ENTITY
    # One the person may not use is refused before anything is shown.
    refused = change(edits, [{"kind": "template", "project": "site", "slug": "deploy"}],
                     credential="api")
    assert refused.status == HTTPStatus.FORBIDDEN


def test_a_number_a_flag_and_text_are_set_and_cleared(edits: ConfigEdits) -> None:
    reply = setting(edits, BOTH, "forks", "set", 20)
    assert texts(reply)["deploy.yml"] == DEPLOY.replace("forks: 5", "forks: 20")
    # Check had none: the new key goes after the nearest key before it.
    assert texts(reply)["check.yml"] == ("name: Check\nplaybook: site.yml\n"
                                         "inventory: inventory.ini\nforks: 20\n"
                                         "credentials: [api]\n")
    assert reply.body["unchanged"] == []
    # Setting what is there is no change; clearing what is not there is none either.
    assert setting(edits, DEPLOY_ONLY, "forks", "set", 5).body["unchanged"] == ["Deploy"]
    assert setting(edits, DEPLOY_ONLY, "become", "clear").body["unchanged"] == ["Deploy"]
    assert "forks" not in texts(setting(edits, DEPLOY_ONLY, "forks", "clear"))["deploy.yml"]
    for key, value in (("verbosity", 3), ("check", True), ("diff", False), ("become", True),
                       ("time_limit", 30), ("time_limit", "none"), ("strategy", "free"),
                       ("inventory", "hosts/prod.ini")):
        saved = setting(edits, DEPLOY_ONLY, key, "set", value)
        assert saved.status == HTTPStatus.OK, (key, saved.body)
        files = [{**item, "base": fingerprint((edits.root / item["path"]).read_text())}
                 for item in saved.body["files"]]
        assert edits.save_many(EDITOR, 60.0, {"org": "web", "files": files}).status == \
            HTTPStatus.OK, key
        got = edits.orgs.watcher.config.organizations["web"].projects["site"].templates["deploy"]
        assert getattr(got, key) == (None if value == "none" else value), key
        # Put it back, so the next one starts from the same file.
        original = {item["path"]: DEPLOY for item in saved.body["files"]}
        for path, text in original.items():
            (edits.root / path).write_text(text)
        edits.orgs.watcher.check()


def test_items_are_added_to_and_taken_from_lists(edits: ConfigEdits) -> None:
    added = setting(edits, BOTH, "tags", "add", "web")
    assert "tags:\n  - web\n" in texts(added)["deploy.yml"]
    assert "tags:\n  - web\n" in texts(added)["check.yml"]
    # The list is read from the file: a single item written without a list is kept.
    (edits.root / SITE / "templates/deploy.yml").write_text(DEPLOY + "skip_tags: slow\n")
    again = setting(edits, DEPLOY_ONLY, "skip_tags", "add", "db")
    assert texts(again)["deploy.yml"].endswith("skip_tags:\n  - slow\n  - db\n")
    assert setting(edits, DEPLOY_ONLY, "skip_tags", "add", "slow").body["unchanged"] == ["Deploy"]
    gone = setting(edits, DEPLOY_ONLY, "skip_tags", "remove", "slow")
    assert "skip_tags" not in texts(gone)["deploy.yml"]
    assert setting(edits, DEPLOY_ONLY, "tags", "remove", "web").body["unchanged"] == ["Deploy"]
    # What a template may ask at launch.
    asked = setting(edits, DEPLOY_ONLY, "ask", "add", "limit")
    assert "ask:\n  - limit\n" in texts(asked)["deploy.yml"]


def test_inventory_and_inventories_are_not_both(edits: ConfigEdits) -> None:
    # Deploy names an inventory file, so named inventories are refused for it...
    refused = setting(edits, DEPLOY_ONLY, "inventories", "add", "prod").body
    assert refused["files"] == []
    assert refused["refused"][0]["name"] == "Deploy"
    assert "inventory" in refused["refused"][0]["error"]
    # ...until its file is cleared; and the other way round.
    (edits.root / SITE / "templates/deploy.yml").write_text("name: Deploy\nplaybook: site.yml\n")
    edits.orgs.watcher.check()
    named = setting(edits, DEPLOY_ONLY, "inventories", "add", "prod")
    assert named.body["files"][0]["text"].endswith("inventories:\n  - prod\n")
    (edits.root / SITE / "templates/deploy.yml").write_text(
        "name: Deploy\nplaybook: site.yml\ninventories: [prod]\n")
    other = setting(edits, DEPLOY_ONLY, "inventory", "set", "inventory.ini").body
    assert "inventories" in other["refused"][0]["error"]


def test_values_the_loader_would_refuse_are_refused_here(edits: ConfigEdits) -> None:
    for key, action, value in (("forks", "set", 0), ("forks", "set", 501), ("forks", "set", True),
                               ("forks", "set", "5"), ("verbosity", "set", 5),
                               ("check", "set", "yes"), ("time_limit", "set", "soon"),
                               ("strategy", "set", "fast"), ("inventory", "set", "../x"),
                               ("tags", "add", "has space"), ("tags", "add", ["a"]),
                               ("ask", "add", "playbook"), ("inventories", "add", "nope"),
                               ("credentials", "add", "nope"), ("name", "set", "x"),
                               ("playbook", "set", "x.yml"), ("forks", "add", 3),
                               ("tags", "set", "a"), ("forks", "wipe", None)):
        reply = setting(edits, DEPLOY_ONLY, key, action, value)
        assert reply.status == HTTPStatus.UNPROCESSABLE_ENTITY, (key, action, value)
    assert setting(edits, [], "forks", "clear").status == HTTPStatus.UNPROCESSABLE_ENTITY


def test_what_the_person_may_not_give_is_refused(edits: ConfigEdits) -> None:
    # An inventory they may not use, and one they may.
    assert setting(edits, DEPLOY_ONLY, "inventories", "add", "staging").status == \
        HTTPStatus.FORBIDDEN
    (edits.root / SITE / "templates/deploy.yml").write_text("name: Deploy\nplaybook: site.yml\n")
    assert setting(edits, DEPLOY_ONLY, "inventories", "add", "prod").status == HTTPStatus.OK
    # Taking one away needs no right to use it; a path on the server is for administrators.
    assert setting(edits, DEPLOY_ONLY, "inventories", "remove", "staging").status == HTTPStatus.OK
    assert setting(edits, DEPLOY_ONLY, "inventory", "set", "/srv/hosts").status == \
        HTTPStatus.FORBIDDEN
    # Someone who may edit nothing is told nothing.
    assert setting(edits, DEPLOY_ONLY, "forks", "set", 2, Identity("sue", "editor")).status == \
        HTTPStatus.NOT_FOUND
