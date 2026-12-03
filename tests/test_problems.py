"""Refusals become problem details with a code, a title and, where it helps, a Guide link."""

from ansible_log_viewer.problems import as_problem, code_of, is_problem


def test_only_refusals_with_a_message_are_problems() -> None:
    assert is_problem({"error": "No."}, 403)
    assert not is_problem({"error": "", "hosts": []}, 200)
    assert not is_problem({"ok": True}, 400)


def test_codes_come_from_the_route_then_the_body_then_the_status() -> None:
    assert code_of({"error": "x", "code": "vault-closed"}, 409) == "vault-closed"
    assert code_of({"error": "x", "sign_in_again": True}, 403) == "sign-in-again"
    assert code_of({"error": "x", "problems": [{"file": "a"}]}, 409) == "config-problems"
    assert code_of({"error": "x"}, 404) == "not-found"
    assert code_of({"error": "x"}, 599) == "server-error"


def test_details_keep_what_the_route_gave_and_link_to_help() -> None:
    found = as_problem({"error": "Saving would leave problems.", "problems": [1]}, 409)
    assert found["detail"] == found["error"] == "Saving would leave problems."
    assert found["problems"] == [1] and found["title"] == "Conflict" and found["status"] == 409
    assert found["help"] == "guide.html#config-files/how-files-are-read"
    assert "help" not in as_problem({"error": "Gone."}, 404)
