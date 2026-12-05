"""People: who can do what, and why."""

# =============================================================================
# Imports
# =============================================================================

from http    import HTTPStatus
from pathlib import Path
from typing  import Any

from antsible.activity       import ActivityLog
from antsible.auth.identity  import Identity
from antsible.auth.local     import Account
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


class FakeAccounts:
    """The local accounts, as the people routes list them."""

    def __init__(self, *accounts: Account) -> None:
        self._accounts = {account.username: account for account in accounts}

    def accounts(self) -> list[Account]:
        return list(self._accounts.values())

    def get(self, username: str) -> Account | None:
        return self._accounts.get(username)


def known_of(tmp_path: Path, org: str, accounts: FakeAccounts,
             person: Identity) -> list[dict[str, str]]:
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", org)
    auth: Any = FakeAuth()
    auth.accounts = accounts
    routes = PeopleRoutes(OrgRoutes(ConfigWatcher(root), ActivityLog(tmp_path / "state"), auth))
    reply = routes.people_of(person, "web")
    assert reply.status == HTTPStatus.OK
    return reply.body["known"]


def test_known_people_are_the_local_accounts_a_wildcard_admits_and_those_named(
        tmp_path: Path) -> None:
    accounts = FakeAccounts(Account("pat", name="Pat", password="scrypt$secret"),
                            Account("off", disabled=True), Account("tester"))
    org = ("name: Web\nmembers: [local:*, oidc:ana, ldap:@ops, everyone]\n"
           "teams:\n  ops: [pam:sam]\n"
           "grants:\n  - to: pam:guest\n    can: view\n    on: all\n"
           "  - to: team:ops\n    can: view\n    on: all\n")
    known = known_of(tmp_path, org, accounts, Identity("pam", "root"))
    ids = [item["id"] for item in known]
    assert ids == ["pam:root", "local:pat", "local:tester", "oidc:ana", "ldap:@ops", "pam:sam",
                   "pam:guest"]
    assert {item["id"]: item["label"] for item in known}["local:pat"] == "Pat (local account)"
    assert "scrypt" not in str(known)


def test_known_people_leave_out_accounts_no_member_rule_admits(tmp_path: Path) -> None:
    accounts = FakeAccounts(Account("pat"), Account("lee"))
    known = known_of(tmp_path, "name: Web\nmembers: [local:pat]\n", accounts,
                     Identity("pam", "root"))
    assert [item["id"] for item in known] == ["pam:root", "local:pat"]


def test_known_people_leave_out_disabled_accounts_even_when_a_rule_names_them(
        tmp_path: Path) -> None:
    accounts = FakeAccounts(Account("off", name="Gone Person", disabled=True), Account("pat"))
    org = ("name: Web\nmembers: [local:*]\n"
           "grants:\n  - to: local:off\n    can: view\n    on: all\n")
    known = known_of(tmp_path, org, accounts, Identity("pam", "root"))
    assert [item["id"] for item in known] == ["pam:root", "local:pat"]
    assert "Gone Person" not in str(known)


def test_known_people_are_only_sent_to_those_who_may_see_people(tmp_path: Path) -> None:
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", "name: Web\nmembers: [local:*]\n")
    auth: Any = FakeAuth()
    auth.accounts = FakeAccounts(Account("pat"))
    routes = PeopleRoutes(OrgRoutes(ConfigWatcher(root), ActivityLog(tmp_path / "state"), auth))
    assert routes.people_of(Identity("local", "stranger"), "web").status == HTTPStatus.NOT_FOUND
