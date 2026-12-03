"""A config change in plain words, before its lines."""

from antsible.change_summary import describe


def test_changes_are_said_plainly() -> None:
    before = "name: Deploy\nlimit: web1\ncredentials: [deploy]\nvars: { port: 80 }\n"
    after  = ("name: Deploy\nlimit: web1,web2\ncredentials: [deploy, vault]\n"
              "vars: { port: 80, tls: true }\n")
    assert set(describe(before, after)) == {"Changes limit from web1 to web1,web2",
                                            "Adds vault to credentials", "Adds vars.tls: on"}


def test_new_removed_and_unreadable_files() -> None:
    assert describe(None, "name: Web\n") == ["Makes this file, for Web"]
    assert describe("name: Web\n", None) == ["Removes this file"]
    assert describe("name: Web\n", "name: Web  # same\n") == ["Changes only layout or comments"]
    assert describe("name: Web\n", "name: [unclosed\n") == []


def test_values_under_secret_looking_names_are_never_repeated() -> None:
    lines = describe("vars:\n  db_password: old-one-123\n  port: 1\n",
                     "vars:\n  db_password: new-one-456\n  port: 2\n  api_token: abc-789\n")
    assert "Changes vars.db_password" in lines and "Adds vars.api_token" in lines
    assert "Changes vars.port from 1 to 2" in lines
    assert not any(secret in line for line in lines
                   for secret in ("old-one-123", "new-one-456", "abc-789"))
