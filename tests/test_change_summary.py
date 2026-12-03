"""A config change in plain words, before its lines."""

from ansible_log_viewer.change_summary import describe


def test_changes_are_said_plainly() -> None:
    before = "name: Deploy\nlimit: web1\nkeys: [deploy]\nvars: { port: 80 }\n"
    after  = ("name: Deploy\nlimit: web1,web2\nkeys: [deploy, vault]\n"
              "vars: { port: 80, tls: true }\n")
    assert set(describe(before, after)) == {"Changes limit from web1 to web1,web2",
                                            "Adds vault to keys", "Adds vars.tls: on"}


def test_new_removed_and_unreadable_files() -> None:
    assert describe(None, "name: Web\n") == ["Makes this file, for Web"]
    assert describe("name: Web\n", None) == ["Removes this file"]
    assert describe("name: Web\n", "name: Web  # same\n") == ["Changes only layout or comments"]
    assert describe("name: Web\n", "name: [unclosed\n") == []
