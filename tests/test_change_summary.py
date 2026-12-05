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


def test_a_list_of_grants_says_which_grant() -> None:
    one = "grants:\n  - { to: everyone, can: view, on: all }\n"
    two = one + "  - { to: 'local:tester', can: view, on: all }\n"
    assert describe(one, two) == ["Adds a grant: local:tester can view on all"]
    assert describe(two, one) == ["Removes a grant: local:tester can view on all"]
    more = one + "  - { to: 'local:tester', can: run, on: [projects, templates] }\n"
    assert describe(two, more) == ["Changes a grant: from local:tester can view on all "
                                   "to local:tester can run on projects, templates"]
    swapped = "grants:\n" + two.split("\n", 1)[1] + one.split("\n", 1)[1]
    assert describe(two, swapped) == ["Reorders grants"]


def test_other_lists_of_mappings_and_counts() -> None:
    hook = "hooks:\n  - { name: a, url: 'https://x', api_token: s3cret }\n"
    added = describe("hooks: []\n", hook)
    assert added == ["Adds an item: name=a, url=https://x, api_token (hidden)"]
    nested = describe("list: [1]\n", "list:\n  - [1]\n")
    assert nested == ["Changes list from 1 to (1 item)"]
    assert describe("list: [[1]]\n", "list: [[1], [2]]\n") == [
        "Changes list from (1 item) to (2 items)"]
