"""Searching runs' output: words, wildcards, or a regular expression, as the pages do."""

# =============================================================================
# Imports
# =============================================================================

from antsible.search import matcher


# =============================================================================
# Tests
# =============================================================================

def test_words_and_wildcards_match_as_on_the_pages() -> None:
    assert matcher("WEB prod")("web01 is in production")
    assert not matcher("web prod")("web01 only")
    assert matcher("web*")("host web01") and not matcher("web*")("myweb01")
    assert matcher("*.prod")("db1.prod")
    assert matcher("")("anything")


def test_a_regular_expression_when_asked_and_none_that_cannot_be_read() -> None:
    assert matcher("^web0[1-3]$", regex=True)("web02")
    assert not matcher("web(", regex=True)("web(")
    assert not matcher("a" * 501, regex=True)("a" * 501)


def test_a_regular_expression_is_searched_apart_from_the_server() -> None:
    from antsible.search import regex_problem, search
    items = [("one", "web01 ok"), ("two", "db01 failed"), ("three", "web02 failed")]
    assert search(items, "^web0[12] (ok|failed)$", regex=True) == ["one", "three"]
    assert search(items, "web failed") == ["three"]
    # Runaway shapes are refused, and a pattern that is still slow is stopped at its deadline.
    assert regex_problem("(.*a){25}") and regex_problem("(a+)+$") and not regex_problem("a+b*")
    assert search([("x", "a" * 5000 + "!")], "(a|aa)*c", regex=True) == []
