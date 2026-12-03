"""Notifications reach the right people at the right times, only allowed addresses are written
to, and a workflow's email and webhook steps never reach what they should not."""

# =============================================================================
# Imports
# =============================================================================

import time

from pathlib import Path
from typing  import Any

import pytest

from antsible                 import notifications as module
from antsible.auth            import local as local_module
from antsible.auth.identity   import Identity
from antsible.auth.service    import AuthService
from antsible.config.loader   import load_config
from antsible.fetcher         import Answer
from antsible.notifications   import Notifier, allowed_address, should_tell

from test_config import write


# =============================================================================
# Helpers
# =============================================================================

ORG = """\
name: Web
members: [local:sam, local:pat]
teams:
  ops: [local:pat]
outbound:
  email: ["@example.com", "boss@elsewhere.org"]
  hosts: [hooks.internal]
"""


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Notifier, Any, list]:
    monkeypatch.setattr(local_module, "SCRYPT_N", 2 ** 10)
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", ORG)
    organization = load_config(root).organizations["web"]
    auth = AuthService(tmp_path / "config", loopback_only=True, state_dir=tmp_path / "state")
    auth.change_settings({"local": {"enabled": True}, "smtp": {
        "enabled": True, "host": "smtp.example.com", "sender": "antsible@example.com"}},
        Identity("setup", "setup"))
    auth.accounts.save("sam", "Sam", "sam@corp.test", False)
    auth.accounts.save("pat", "Pat", "pat@corp.test", False)
    sent: list[tuple[str, str, str]] = []
    monkeypatch.setattr(module.mail, "send", lambda _settings, to, subject, text:
                        sent.append((to, subject, text)))
    return Notifier(tmp_path / "state", auth, root, tmp_path / "runs"), organization, sent


def delivered(sent: list, count: int) -> list:
    for _ in range(250):
        if len(sent) >= count:
            return sent
        time.sleep(0.02)
    raise AssertionError(f"only {len(sent)} of {count} messages were sent")


# =============================================================================
# Tests
# =============================================================================

def test_when_each_rule_wants_to_hear() -> None:
    assert should_tell("failure", "failed", None) and should_tell("failure", "timed out", "x")
    assert not should_tell("failure", "finished", "failed")
    assert should_tell("fixed", "finished", "failed") and not should_tell("fixed", "finished", None)
    assert should_tell("always", "finished", None) and not should_tell("always", "cancelled", None)


def test_only_allowed_addresses_or_members_accounts(setup: Any) -> None:
    notifier, organization, _ = setup
    assert allowed_address(organization, "anyone@example.com")
    assert not allowed_address(organization, "anyone@example.com.evil.org")
    assert notifier.recipients(organization, ["team:ops", "evil@elsewhere.org",
                                              "boss@elsewhere.org", "sam@corp.test"]) \
        == ["pat@corp.test", "boss@elsewhere.org", "sam@corp.test"]


def test_a_failure_then_a_fix_are_told_and_subscribers_hear_too(setup: Any, tmp_path: Path) -> None:
    notifier, organization, sent = setup
    write(tmp_path / "antsible.d", "preferences/local/sam.yml",
          "options:\n  subscriptions:\n    - { thing: template:site/deploy, when: always }\n")
    rule = {"when": "fixed", "to": ["team:ops"]}
    notifier.ended(organization, "template:site/deploy", "Deploy", "failed", "local:sam", "", rule)
    assert [to for to, _, _ in delivered(sent, 1)] == ["sam@corp.test"]
    notifier.ended(organization, "template:site/deploy", "Deploy", "finished", "local:sam",
                   "https://antsible.example.com/run.html#r1", rule)
    second = delivered(sent, 3)[1:]
    assert sorted(to for to, _, _ in second) == ["pat@corp.test", "sam@corp.test"]
    assert "works again" in second[0][1] and "run.html#r1" in second[0][2]


def test_an_email_step_fills_in_and_never_writes_to_strangers(setup: Any) -> None:
    notifier, organization, sent = setup
    ok, said = notifier.email_step(organization, {"to": ["stranger@evil.org"], "subject": "x"}, {})
    assert not ok and "None of its recipients" in said
    ok, said = notifier.email_step(organization, {
        "to": ["ops@example.com"], "subject": "Release {{ workflow.release }}",
        "text": "Step check: {{ steps.check.state }}"},
        {"workflow": {"release": "v7"}, "steps": {"check": {"state": "succeeded"}}})
    assert ok and sent[-1] == ("ops@example.com", "Release v7", "Step check: succeeded")


def test_a_webhook_step_goes_through_the_checked_fetcher(setup: Any,
                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    notifier, organization, _ = setup
    seen: dict[str, Any] = {}

    def fake(url: str, **options: Any) -> Answer:
        seen.update(url=url, **options)
        return Answer(204, b"")
    monkeypatch.setattr(module, "fetch", fake)
    ok, said = notifier.webhook_step(organization, {
        "url": "https://hooks.internal/release", "body": {"release": "{{ workflow.release }}"}},
        {"workflow": {"release": "v7"}}, "token-value-1234")
    assert ok and "answered 204" in said
    assert seen["body"] == b'{"release": "v7"}'
    assert seen["headers"]["Authorization"] == "Bearer token-value-1234"
    assert seen["allowed"] == frozenset({"hooks.internal"})


def test_a_webhook_step_sends_its_token_only_to_the_host_it_names(
        setup: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """{{ }} may fill in the path or query, never the host: an answer that names the host
    would send the step's token wherever the launcher likes."""
    notifier, organization, _ = setup
    monkeypatch.setattr(module, "fetch", lambda *_, **__: pytest.fail("fetched"))
    for url in ("https://{{ workflow.host }}/release",
                "https://hooks.internal{{ workflow.host }}/x"):
        ok, said = notifier.webhook_step(organization, {"url": url},
                                         {"workflow": {"host": "evil.example"}}, "token-1234567")
        assert not ok and "host" in said, said
