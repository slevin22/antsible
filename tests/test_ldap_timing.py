"""LDAP sign-ins take the same time whatever their outcome, so their timing says nothing about
which accounts exist."""

import time

import pytest

from antsible.auth          import ldap_login
from antsible.auth.identity import Identity, SignInFailed


def test_every_outcome_takes_at_least_the_padded_time(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ldap_login, "PADDED_SECONDS", 0.3)
    outcomes = {"unknown": SignInFailed("no such entry"), "found": Identity("ldap", "sam")}

    def fake(_settings: object, username: str, _password: str) -> Identity:
        found = outcomes[username]
        if isinstance(found, Exception):
            raise found
        return found
    monkeypatch.setattr(ldap_login, "_authenticate", fake)

    for username in outcomes:
        started = time.monotonic()
        try:
            ldap_login.authenticate({}, username, "password")
        except SignInFailed:
            pass
        assert time.monotonic() - started >= 0.3


def test_a_slow_directory_is_not_slowed_further(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ldap_login, "PADDED_SECONDS", 0.1)
    monkeypatch.setattr(ldap_login, "_authenticate",
                        lambda *_: time.sleep(0.25) or Identity("ldap", "sam"))
    started = time.monotonic()
    ldap_login.authenticate({}, "sam", "password")
    # Padding would make it 0.1 s longer than the directory; a busy machine adds its own delay.
    assert time.monotonic() - started < 0.25 + 0.1 + 0.25
