"""Changing config files from the GUI: checks before saving, conflicts, links and permissions."""

# =============================================================================
# Imports
# =============================================================================

from http    import HTTPStatus
from pathlib import Path
from typing  import Any

import pytest

from antsible.activity       import ActivityLog
from antsible.auth.identity  import Identity, TokenScope
from antsible.config.watcher import ConfigWatcher
from antsible.config.edits   import ConfigEdits, fingerprint
from antsible.routes.orgs    import OrgRoutes

from test_config      import write
from test_routes_orgs import FakeAuth


# =============================================================================
# Constants
# =============================================================================

ORG = """\
name: Web
members: [pam:editor, pam:viewer]
grants:
  - to: pam:editor
    can: edit
    on: project:Site
  - to: pam:viewer
    can: view
    on: projects
"""

TEMPLATE = "name: Deploy\nplaybook: site.yml\ninventory: inventory.ini\n"
WORKFLOW = ("name: Release\nsteps:\n  first: { run: deploy }\n"
            "  second: { run: deploy, after: first }\n")
PLACE    = "orgs/web/projects/site/templates/deploy.yml"

ROOT   = Identity("pam", "root")
EDITOR = Identity("pam", "editor")
VIEWER = Identity("pam", "viewer")


# =============================================================================
# Helpers
# =============================================================================

@pytest.fixture
def edits(tmp_path: Path) -> ConfigEdits:
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", ORG)
    write(root, "orgs/web/projects/site/project.yml", "name: Site\nrepository: { path: /srv }\n")
    write(root, PLACE, TEMPLATE)
    watcher = ConfigWatcher(root)
    assert watcher.config.problems == []
    auth: Any = FakeAuth()
    return ConfigEdits(OrgRoutes(watcher, ActivityLog(tmp_path / "state"), auth))


def save(edits: ConfigEdits, person: Identity, path: str, text: str, base: str | None = None,
         age: float | None = 60.0) -> Any:
    current = edits.root / path
    if base is None:
        base = fingerprint(current.read_text() if current.is_file() else None)
    return edits.save(person, age, {"path": path, "text": text, "base": base})


# =============================================================================
# Tests
# =============================================================================

def test_a_check_shows_every_problem_without_saving(edits: ConfigEdits) -> None:
    reply = edits.check(EDITOR, None, {"path": PLACE, "text": "name: Deploy\n"})
    assert any("playbook" in found["message"] for found in reply.body["problems"])
    assert (edits.root / PLACE).read_text() == TEMPLATE
    assert edits.check(EDITOR, None, {"path": PLACE, "text": TEMPLATE}).body["problems"] == []


def test_a_check_draws_a_workflow(edits: ConfigEdits) -> None:
    path  = "orgs/web/projects/site/workflows/release.yml"
    reply = edits.check(EDITOR, None, {"path": path, "text": WORKFLOW})
    assert [step["name"] for step in reply.body["workflow"]["steps"]] == ["first", "second"]


def test_saving_writes_the_file_and_reloads(edits: ConfigEdits, tmp_path: Path) -> None:
    reply = save(edits, EDITOR, PLACE, TEMPLATE.replace("Deploy", "Deploy site"))
    assert reply.status == HTTPStatus.OK, reply.body
    config = edits.orgs.watcher.config
    assert config.organizations["web"].projects["site"].templates["deploy"].name == "Deploy site"
    assert ActivityLog(tmp_path / "state").latest("web")[0]["action"] == "config.save"


def test_new_files_can_be_created(edits: ConfigEdits) -> None:
    path = "orgs/web/projects/site/workflows/release.yml"
    assert save(edits, EDITOR, path, WORKFLOW, base="").status == HTTPStatus.OK
    assert "release" in edits.orgs.watcher.config.organizations["web"].projects["site"].workflows


def test_problems_and_conflicts_stop_a_save(edits: ConfigEdits) -> None:
    assert save(edits, EDITOR, PLACE, "name: Deploy\n").status == HTTPStatus.UNPROCESSABLE_ENTITY
    stale = save(edits, EDITOR, PLACE, TEMPLATE, base=fingerprint("something older"))
    assert stale.status == HTTPStatus.CONFLICT
    assert (edits.root / PLACE).read_text() == TEMPLATE


def test_links_to_shared_pieces_are_edited_where_they_live(edits: ConfigEdits) -> None:
    write(edits.root, "orgs/web/shared/deploy.yml", TEMPLATE)
    link = edits.root / "orgs/web/projects/site/templates/linked.yml"
    link.symlink_to(edits.root / "orgs/web/shared/deploy.yml")
    reply = save(edits, ROOT, "orgs/web/projects/site/templates/linked.yml", TEMPLATE)
    assert reply.status == HTTPStatus.CONFLICT
    assert "orgs/web/shared/deploy.yml" in reply.body["error"]


@pytest.mark.parametrize("path", [
    "orgs/web/../../etc/passwd.yml", "orgs/web/projects/site/templates/deploy.txt",
    "/etc/antsible.yml", "orgs/web/.hidden.yml", "orgs/Web/org.yml",
])
def test_only_config_files_inside_an_organization_can_be_written(edits: ConfigEdits,
                                                                  path: str) -> None:
    assert save(edits, ROOT, path, "name: X\n", base="").status == HTTPStatus.NOT_FOUND


def test_people_need_edit_on_what_the_file_belongs_to(edits: ConfigEdits) -> None:
    assert save(edits, VIEWER, PLACE, TEMPLATE).status == HTTPStatus.NOT_FOUND
    assert save(edits, EDITOR, "orgs/web/org.yml", ORG).status == HTTPStatus.NOT_FOUND
    assert save(edits, ROOT, "orgs/web/org.yml", ORG).status == HTTPStatus.OK


def test_who_may_do_what_is_changed_by_people_not_tokens(edits: ConfigEdits) -> None:
    token = Identity("pam", "root", frozenset(), TokenScope("t1", "bot", "web", "admin"))
    refused = save(edits, token, "orgs/web/org.yml", ORG, age=None)
    assert refused.status == HTTPStatus.FORBIDDEN and refused.body["code"] == "not-for-tokens"
    # However long ago its person signed in.
    assert save(edits, ROOT, "orgs/web/org.yml", ORG, age=3600.0).status == HTTPStatus.OK


def test_moving_into_a_group_folder(edits: ConfigEdits) -> None:
    to    = "orgs/web/projects/site/templates/Deploys/Web"
    reply = edits.move(EDITOR, None, {"from": PLACE, "to": to})
    assert reply.status == HTTPStatus.OK, reply.body
    template = edits.orgs.watcher.config.organizations["web"].projects["site"].templates["deploy"]
    assert template.group == ("Deploys", "Web")
    back = edits.move(EDITOR, None, {"from": f"{to}/deploy.yml",
                                     "to": "orgs/web/projects/site/templates"})
    assert back.status == HTTPStatus.OK
    assert not (edits.root / "orgs/web/projects/site/templates/Deploys").exists()


def test_moves_stay_inside_one_project_and_kind(edits: ConfigEdits) -> None:
    for to in ("orgs/web/projects/site/workflows", "orgs/web/projects/other/templates",
               "orgs/web/projects/site/templates/../../x"):
        assert edits.move(EDITOR, None, {"from": PLACE, "to": to}).status == HTTPStatus.NOT_FOUND
    assert edits.move(VIEWER, None, {"from": PLACE, "to": "orgs/web/projects/site/templates/A"}) \
        .status == HTTPStatus.NOT_FOUND


def test_several_files_are_checked_and_saved_together(edits: ConfigEdits) -> None:
    folder = "orgs/web/projects/site/workflows/release.d"
    first  = {"path": f"{folder}/workflow.yml", "text": "name: Release\n", "base": ""}
    step   = {"path": f"{folder}/steps.d/first.yml", "text": "run: deploy\n", "base": ""}
    alone  = edits.save_many(EDITOR, None, {"files": [first]})
    assert alone.status == HTTPStatus.UNPROCESSABLE_ENTITY
    assert not (edits.root / folder).exists()
    both = edits.save_many(EDITOR, None, {"files": [first, step]})
    assert both.status == HTTPStatus.OK, both.body
    workflow = edits.orgs.watcher.config.organizations["web"].projects["site"].workflows["release"]
    assert [item.name for item in workflow.steps] == ["first"]
    piece = edits.root / folder / "steps.d/first.yml"
    second = {"path": f"{folder}/steps.d/second.yml", "text": "run: deploy\n", "base": ""}
    swap = edits.save_many(EDITOR, None, {"files": [second], "remove": [
        {"path": f"{folder}/steps.d/first.yml", "base": fingerprint(piece.read_text())}]})
    assert swap.status == HTTPStatus.OK, swap.body
    assert not piece.exists()
    changed = {**second, "text": "run: deploy\nafter: x\n"}
    stale   = edits.save_many(EDITOR, None, {"files": [changed]})
    assert stale.status == HTTPStatus.CONFLICT
    assert edits.check_many(EDITOR, None, {"files": [first], "focus": first["path"]}).status == \
        HTTPStatus.OK


def test_only_administrators_change_the_instance_file(edits: ConfigEdits) -> None:
    body = {"path": "instance.yml", "text": "name: Ops\ndefault_organization: web\n", "base": ""}
    assert edits.save(EDITOR, 0, body).status == HTTPStatus.NOT_FOUND
    wrong = edits.check(ROOT, 0, {**body, "text": "default_organization: nowhere\n"})
    assert any("nowhere" in item["message"] for item in wrong.body["problems"])
    assert edits.save(ROOT, 0, body).status == HTTPStatus.OK
    assert edits.orgs.watcher.config.instance.name == "Ops"


def test_an_administrator_can_start_a_new_organization(edits: ConfigEdits) -> None:
    body = {"path": "orgs/ops/org.yml", "text": "name: Ops\nmembers: [pam:root]\n", "base": ""}
    assert edits.save(EDITOR, 0, body).status == HTTPStatus.NOT_FOUND
    assert edits.save(ROOT, 0, body).status == HTTPStatus.OK
    assert "ops" in edits.orgs.watcher.config.organizations


def test_nothing_is_saved_into_an_organization_that_has_no_org_file(edits: ConfigEdits) -> None:
    project = {"path": "orgs/default/projects/site/project.yml",
               "text": "name: Site\nrepository: { path: /srv }\n", "base": ""}
    alone = edits.save(ROOT, 0, project)
    assert alone.status == HTTPStatus.CONFLICT
    assert "no organization “default”" in alone.body["error"]
    assert not (edits.root / "orgs/default").exists()
    many = edits.save_many(ROOT, 0, {"files": [project]})
    assert many.status == HTTPStatus.CONFLICT
    made = edits.save_many(ROOT, 0, {"files": [
        {"path": "orgs/default/org.yml", "text": "name: Default\nmembers: [pam:root]\n",
         "base": ""}, project]})
    assert made.status == HTTPStatus.OK, made.body


def test_pages_are_told_what_a_person_may_write_by_the_rule_saving_uses(
        edits: ConfigEdits) -> None:
    assert edits.writable(ROOT, "web").body == {"organization": True, "projects": ["site"]}
    assert edits.writable(EDITOR, "web").body == {"organization": False, "projects": ["site"]}
    assert edits.writable(VIEWER, "web").body == {"organization": False, "projects": []}
    assert edits.writable(Identity("pam", "stranger"), "web").status == HTTPStatus.NOT_FOUND
    # One file: a project's for its editors, org.yml for the organization's administrators.
    assert edits.writable(EDITOR, "web", PLACE).body["file"]
    assert not edits.writable(EDITOR, "web", "orgs/web/org.yml").body["file"]
    assert not edits.writable(VIEWER, "web", PLACE).body["file"]
    assert edits.writable(ROOT, "web", "instance.yml").body["file"]
    assert not edits.writable(EDITOR, "web", "instance.yml").body["file"]
    # What it says matches what saving does.
    new_project = {"path": "orgs/web/projects/new/project.yml",
                   "text": "name: New\nrepository: { path: /srv }\n", "base": ""}
    assert edits.save(EDITOR, 0, new_project).status == HTTPStatus.NOT_FOUND


def test_an_item_can_be_linked_into_another_group_and_taken_out(edits: ConfigEdits) -> None:
    group = "orgs/web/projects/site/templates/Nightly"
    reply = edits.link(EDITOR, 0, {"from": PLACE, "to": group})
    assert reply.status == HTTPStatus.OK, reply.body
    template = edits.orgs.watcher.config.organizations["web"].projects["site"].templates["deploy"]
    assert template.also_in == (("Nightly",),)
    assert edits.link(EDITOR, 0, {"from": PLACE, "to": group}).status == HTTPStatus.CONFLICT
    assert edits.link(VIEWER, 0, {"from": PLACE, "to": group}).status == HTTPStatus.NOT_FOUND
    assert edits.unlink(EDITOR, 0, {"path": PLACE}).status == HTTPStatus.NOT_FOUND
    assert edits.unlink(EDITOR, 0, {"path": f"{group}/deploy.yml"}).status == HTTPStatus.OK
    assert not (edits.root / group).exists()
    assert (edits.root / PLACE).is_file()


def test_org_wide_files_need_the_organizations_admins(edits: ConfigEdits) -> None:
    text = (edits.root / "orgs/web/org.yml").read_text() + "\n"
    assert save(edits, EDITOR, "orgs/web/org.yml", text).status == HTTPStatus.NOT_FOUND
    wanted = "orgs/web/credentials.yml"
    assert save(edits, EDITOR, wanted, "credentials: {}\n").status == HTTPStatus.NOT_FOUND
    assert save(edits, ROOT, wanted, "credentials: {}\n").status == HTTPStatus.OK


def test_an_editor_cannot_reach_beyond_their_own_rights(edits: ConfigEdits) -> None:
    save(edits, ROOT, "orgs/web/credentials.yml",
         "credentials:\n  deploy: { kind: token }\n  local: { kind: token, stored: env:HOME }\n")
    reply = save(edits, EDITOR, PLACE, TEMPLATE + "credentials: [deploy]\n")
    assert reply.status == HTTPStatus.UNPROCESSABLE_ENTITY
    assert any("may not use the credential" in item["message"] for item in reply.body["problems"])
    reply = save(edits, EDITOR, PLACE, TEMPLATE.replace("inventory.ini", "/etc/hosts"))
    assert any("path on the server" in item["message"] for item in reply.body["problems"])
    project = "name: Site\nrepository: { path: /var/lib }\n"
    reply = save(edits, EDITOR, "orgs/web/projects/site/project.yml", project)
    assert any("folder on the server" in item["message"] for item in reply.body["problems"])
    # What was already there keeps working for those who edit something else.
    assert save(edits, EDITOR, PLACE, TEMPLATE + "description: Changed\n").status == HTTPStatus.OK


def test_a_webhook_step_may_send_only_a_credential_its_writer_may_use(edits: ConfigEdits) -> None:
    save(edits, ROOT, "orgs/web/credentials.yml", "credentials:\n  deploy: { kind: token }\n")
    place = "orgs/web/projects/site/workflows/tell.yml"
    step  = "name: Tell\nsteps:\n  tell:\n    webhook: { url: \"%s\", credential: deploy }\n"
    reply = save(edits, EDITOR, place, step % "https://example.test/x")
    assert reply.status == HTTPStatus.UNPROCESSABLE_ENTITY
    assert any("a webhook you write may not send it" in item["message"]
               for item in reply.body["problems"])
    # Never in the clear, whoever writes it; and a step already there stays for other edits.
    clear = save(edits, ROOT, place, step % "http://example.test/x")
    assert any("https:// address" in item["message"] for item in clear.body["problems"])
    assert save(edits, ROOT, place, step % "https://example.test/x").status == HTTPStatus.OK
    later = (step % "https://example.test/x").replace("name: Tell", "name: Tell them")
    assert save(edits, EDITOR, place, later).status == HTTPStatus.OK


def test_a_link_cannot_be_made_to_reach_outside_its_folder(edits: ConfigEdits) -> None:
    kind = edits.root / "orgs/web/projects/site/templates"
    (kind / "g").mkdir()
    (kind / "x").symlink_to("..", target_is_directory=True)
    reply = edits.link(EDITOR, 0, {"from": PLACE, "to": "orgs/web/projects/site/templates/x/g"})
    assert reply.status == HTTPStatus.NOT_FOUND
    assert not (kind / "g" / "deploy.yml").exists()


def test_a_group_cannot_be_linked_or_moved_into_itself(edits: ConfigEdits) -> None:
    """A group linked into its own child would be a loop (A/B/A -> ..) that breaks every
    later check of the organization's config; a move there cannot happen at all."""
    kind  = "orgs/web/projects/site/templates"
    group = edits.root / kind / "A"
    (group / "B").mkdir(parents=True)
    (group / "deploy.yml").write_text((edits.root / PLACE).read_text())
    (edits.root / PLACE).unlink()
    edits.orgs.watcher.check()
    for action in (edits.link, edits.move):
        for to in (f"{kind}/A/B", f"{kind}/A"):
            reply = action(EDITOR, 0, {"from": f"{kind}/A", "to": to})
            assert reply.status == HTTPStatus.CONFLICT, (action.__name__, to, reply.body)
    assert not (group / "B" / "A").exists() and not (group / "B" / "A").is_symlink()
    assert save(edits, EDITOR, f"{kind}/A/deploy.yml",
                TEMPLATE + "description: Still saves\n").status == HTTPStatus.OK


def test_a_new_group_stays_while_empty_and_goes_only_when_empty(edits: ConfigEdits) -> None:
    group = "orgs/web/projects/site/templates/Nightly/Checks"
    assert edits.make_group(VIEWER, 0, {"path": group}).status == HTTPStatus.NOT_FOUND
    assert edits.make_group(EDITOR, 0, {"path": "orgs/web/projects/site/templates/x.d"}) \
        .status == HTTPStatus.NOT_FOUND
    assert edits.make_group(EDITOR, 0, {"path": "orgs/web/projects/site/templates/../x"}) \
        .status == HTTPStatus.NOT_FOUND
    assert edits.make_group(EDITOR, 0, {"path": group}).status == HTTPStatus.OK
    assert (edits.root / group / ".keep").is_file()
    assert edits.make_group(EDITOR, 0, {"path": group}).status == HTTPStatus.CONFLICT
    edits.orgs.watcher.check()
    assert edits.orgs.watcher.config.problems == []
    # Moving something in and out leaves the group where it was.
    assert edits.move(EDITOR, 0, {"from": PLACE, "to": group}).status == HTTPStatus.OK
    assert edits.remove_group(EDITOR, 0, {"path": group}).status == HTTPStatus.CONFLICT
    moved_back = edits.move(EDITOR, 0, {"from": f"{group}/deploy.yml",
                                        "to": "orgs/web/projects/site/templates"})
    assert moved_back.status == HTTPStatus.OK
    assert (edits.root / group).is_dir()
    assert edits.remove_group(EDITOR, 0, {"path": group}).status == HTTPStatus.OK
    assert not (edits.root / "orgs/web/projects/site/templates/Nightly").exists()


def test_only_organization_administrators_allow_more_of_ansible_cfg(edits: ConfigEdits) -> None:
    path = "orgs/web/projects/site/project.yml"
    text = ("name: Site\nrepository: { path: /srv }\n"
            "ansible_cfg:\n  allow: [defaults.log_path]\n")
    refused = save(edits, EDITOR, path, text)
    assert refused.status == HTTPStatus.UNPROCESSABLE_ENTITY
    assert "administrators may allow ansible.cfg settings" in str(refused.body)
    assert save(edits, ROOT, path, text).status == HTTPStatus.OK
    project = edits.orgs.watcher.config.organizations["web"].projects["site"]
    assert project.cfg_allowed == ("defaults.log_path",)
    # Editing something else in the file keeps what an administrator allowed.
    kept = text.replace("name: Site", "name: Site\ndescription: The site")
    assert save(edits, EDITOR, path, kept).status == HTTPStatus.OK


def test_a_folder_is_removed_whole_once_nothing_uses_what_is_in_it(edits: ConfigEdits) -> None:
    write(edits.root, "orgs/web/projects/site/templates/check/template.yml", TEMPLATE)
    write(edits.root, "orgs/web/projects/site/templates/check/survey.d/10-where.yml",
          "where: { type: text }\n")
    (edits.root / "orgs/web/projects/site/templates/check/notes.txt").write_text("kept by hand")
    write(edits.root, "orgs/web/projects/site/workflows/uses.yml",
          "name: Uses\nsteps:\n  one: { run: check }\n")
    edits.orgs.watcher.check()
    folder = {"path": "orgs/web/projects/site/templates/check/"}

    # A workflow still runs it, so nothing is removed.
    checked = edits.check_many(EDITOR, None, {"remove_folders": [folder]})
    assert checked.body["problems"] and sorted(checked.body["removing"]) == [
        "orgs/web/projects/site/templates/check/notes.txt",
        "orgs/web/projects/site/templates/check/survey.d/10-where.yml",
        "orgs/web/projects/site/templates/check/template.yml"]
    assert edits.save_many(EDITOR, None, {"remove_folders": [folder]}).status == \
        HTTPStatus.UNPROCESSABLE_ENTITY
    assert (edits.root / folder["path"]).is_dir()

    uses = edits.root / "orgs/web/projects/site/workflows/uses.yml"
    gone = edits.save_many(EDITOR, None, {
        "remove": [{"path": str(uses.relative_to(edits.root)),
                    "base": fingerprint(uses.read_text())}],
        "remove_folders": [folder]})
    assert gone.status == HTTPStatus.OK
    assert not (edits.root / folder["path"]).exists()
    assert (edits.root / "orgs/web/projects/site/templates").is_dir()


def test_folders_are_removed_only_where_the_person_may_edit(edits: ConfigEdits) -> None:
    for path in ["orgs/web/projects/site/", "orgs/web/", "orgs/web/projects/../",
                 "orgs/web/nowhere/"]:
        refused = edits.save_many(VIEWER if path.endswith("site/") else EDITOR, None,
                                  {"remove_folders": [{"path": path}]})
        assert refused.status == HTTPStatus.NOT_FOUND, path
    assert (edits.root / "orgs/web/projects/site/project.yml").is_file()


def test_a_workflow_step_runs_only_workflows_its_writer_may_run(edits: ConfigEdits) -> None:
    save(edits, ROOT, "orgs/web/projects/secret/project.yml",
         "name: Secret\nrepository: { path: /srv }\n")
    save(edits, ROOT, "orgs/web/projects/secret/templates/prod.yml", TEMPLATE)
    assert save(edits, ROOT, "orgs/web/projects/secret/workflows/rel.yml",
                "name: Rel\nsteps:\n  a: { run: deploy }\n").status == HTTPStatus.OK
    refused = save(edits, EDITOR, "orgs/web/projects/site/workflows/y.yml",
                   "name: Y\nsteps:\n  a: { workflow: secret/rel }\n")
    assert refused.status == HTTPStatus.UNPROCESSABLE_ENTITY
    assert any("may not run the workflow" in found["message"]
               for found in refused.body["problems"])
