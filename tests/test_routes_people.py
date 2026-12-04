"""People: who can do what, and why."""

# =============================================================================
# Imports
# =============================================================================

from http    import HTTPStatus
from pathlib import Path
from typing  import Any

from antsible.activity       import ActivityLog
from antsible.auth.identity  import Identity
from antsible.config.watcher import ConfigWatcher
from antsible.routes.orgs    import OrgRoutes
from antsible.routes.people  import PeopleRoutes

from test_config     import write
from test_routes_orgs import FakeAuth


# =============================================================================
# Constants
# =============================================================================

ORG = """\
name: Web
members: [pam:sam, pam:pat]
teams:
  ops: [pam:pat]
grants:
  - to: pam:sam
    can: view
    on: all
  - to: team:ops
    can: run
    on: project:Site
  - to: everyone
    can: view
    on: projects
"""


# =============================================================================
# Tests
# =============================================================================

def test_the_grid_says_what_each_principal_holds_and_why(tmp_path: Path) -> None:
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", ORG)
    write(root, "orgs/web/projects/site/project.yml", "name: Site\nrepository: { path: /srv }\n")
    auth: Any = FakeAuth()
    routes = PeopleRoutes(OrgRoutes(ConfigWatcher(root), ActivityLog(tmp_path / "state"), auth))
    reply  = routes.people_of(Identity("pam", "sam"), "web")
    assert reply.status == HTTPStatus.OK
    rows = {row["principal"]: row["cells"] for row in reply.body["grid"]}
    assert list(rows) == ["pam:sam", "pam:pat", "team:ops", "everyone"]
    assert rows["pam:pat"]["site"]["level"] == "run"
    assert {grant["to"] for grant in rows["pam:pat"]["site"]["grants"]} == {"team:ops", "everyone"}
    assert rows["pam:sam"]["organization"]["level"] == "view"
    assert rows["pam:pat"]["organization"]["level"] is None
    assert not reply.body["can_edit"]
    assert routes.people_of(Identity("pam", "stranger"), "web").status == HTTPStatus.NOT_FOUND


def test_a_grant_to_a_non_member_gets_a_row_and_the_administrators_are_named(
        tmp_path: Path) -> None:
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", ORG + "  - to: pam:guest\n    can: view\n    on: all\n")
    write(root, "orgs/web/projects/site/project.yml", "name: Site\nrepository: { path: /srv }\n")
    auth: Any = FakeAuth()
    auth.settings["access"]["admins"] = ["pam:root"]
    routes = PeopleRoutes(OrgRoutes(ConfigWatcher(root), ActivityLog(tmp_path / "state"), auth))
    body = routes.people_of(Identity("pam", "sam"), "web").body
    assert "pam:guest" in [row["principal"] for row in body["grid"]]
    assert body["instance_admins"] == ["pam:root"]
