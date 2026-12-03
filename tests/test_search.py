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
