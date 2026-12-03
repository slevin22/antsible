"""Conditions in workflows: Ansible-style expressions in Jinja's sandbox."""

# =============================================================================
# Imports
# =============================================================================

import pytest

from ansible_log_viewer.conditions import (ConditionFailed, evaluate, expression_problem,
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
