"""Conditions in workflows: Ansible-style expressions in Jinja's sandbox."""

# =============================================================================
# Imports
# =============================================================================

import pytest

from antsible.conditions import (ConditionFailed, evaluate, expression_problem,
                                           is_true)


# =============================================================================
# Tests
# =============================================================================

def test_conditions_read_like_ansible() -> None:
    context = {"workflow": {"env": "production", "count": 3, "hosts": ["a", "b"]}}
    assert is_true("workflow.env == 'production'", context)
    assert is_true("{{ workflow.count > 2 and 'a' in workflow.hosts }}", context)
    assert not is_true("workflow.missing", context)
    assert evaluate("workflow.hosts | length", context) == 2
    assert not is_true("'false'", context)


def test_unreadable_expressions_are_reported() -> None:
    assert expression_problem("workflow.env ==") is not None
    assert expression_problem("workflow.env == 'x'") is None
    assert "longer" in str(expression_problem("x" * 600))


@pytest.mark.parametrize("expression", [
    "workflow.__class__.__mro__",
    "().__class__.__base__.__subclasses__()",
    "workflow.update({'env': 'x'})",
])
def test_the_sandbox_keeps_expressions_from_reaching_python(expression: str) -> None:
    context = {"workflow": {"env": "staging"}}
    with pytest.raises(ConditionFailed):
        evaluate(expression, context)
    assert context == {"workflow": {"env": "staging"}}


@pytest.mark.parametrize("expression", [
    "3**99999999 > 0", "(9**9)**(9**9)", "'a' * 10**9", "[1] * 10**8", "'a'|center(10**9)",
    "'a'|indent(10**9)", "lipsum(n=10**6)", "'%999999999s' % 1", "'{:>999999999}'.format(1)",
    "[1]|slice(10**9)|list", "range(10**6)|list", "'%s'|format('x')|center(10**8)",
    "[1] * 1000 * 1000",
])
def test_an_expression_cannot_eat_the_server(expression: str) -> None:
    """Anyone in an organization can have an expression worked out (the {{ }} preview), so no
    expression may build a huge number, text or list: each is refused, quickly."""
    import time
    started = time.monotonic()
    with pytest.raises(ConditionFailed):
        evaluate(expression, {})
    assert time.monotonic() - started < 1


def test_ordinary_arithmetic_and_text_still_work() -> None:
    context = {"workflow": {"count": 4, "name": "web"}}
    assert evaluate("workflow.count * 2", context) == 8
    assert evaluate("2 ** 10", context) == 1024
    assert evaluate("'ab' * 3", context) == "ababab"
    assert evaluate("workflow.name|center(9)", context) == "   web   "
    assert evaluate("'%s-%02d' % (workflow.name, 7)", context) == "web-07"
    assert evaluate("range(3)|list", context) == [0, 1, 2]
    assert evaluate("[workflow.name, 'db']|join(',')", context) == "web,db"


def test_a_long_expression_is_refused_when_worked_out_too() -> None:
    with pytest.raises(ConditionFailed, match="longer than"):
        evaluate("1 + " * 200 + "1", {})


def test_a_failure_never_quotes_the_values_it_read() -> None:
    with pytest.raises(ConditionFailed) as failure:
        evaluate("[1] | map(workflow.pw) | list", {"workflow": {"pw": "hunter22-secret"}})
    assert "hunter22-secret" not in str(failure.value)
