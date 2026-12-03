"""Requests to addresses people write are checked: no internal addresses unless allowed, the
checked address is the one connected to, https only unless allowed, and no redirects."""

import socket

import pytest

from antsible import fetcher
from antsible.fetcher import FetchRefused, fetch, resolve


def lookup(answers: dict[str, list[str]]):
    def found(host: str, port: int, **_: object) -> list[tuple]:
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port))
                for address in answers[host]]
    return found


@pytest.mark.parametrize("address", ["127.0.0.1", "10.1.2.3", "192.168.0.10", "169.254.169.254",
                                     "::1", "fd00::1", "0.0.0.0", "::ffff:10.0.0.1",
                                     # Carrier-grade NAT: Tailscale, and a cloud's metadata.
                                     "100.64.0.1", "100.100.100.200", "198.18.0.1"])
def test_internal_addresses_are_refused(monkeypatch: pytest.MonkeyPatch, address: str) -> None:
    monkeypatch.setattr(fetcher.socket, "getaddrinfo", lookup({"evil.example": [address]}))
    with pytest.raises(FetchRefused, match="internal address"):
        resolve("evil.example", 443, frozenset())


def test_one_internal_answer_among_public_ones_is_enough_to_refuse(
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fetcher.socket, "getaddrinfo",
                        lookup({"mixed.example": ["93.184.216.34", "10.0.0.5"]}))
    with pytest.raises(FetchRefused):
        resolve("mixed.example", 443, frozenset())


def test_an_allowed_host_may_be_internal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fetcher.socket, "getaddrinfo", lookup({"hooks.internal": ["10.0.0.5"]}))
    assert resolve("hooks.internal", 443, frozenset({"hooks.internal"})) == "10.0.0.5"


@pytest.mark.parametrize("url, said", [
    ("file:///etc/passwd", "https://"), ("ftp://example.com/x", "https://"),
    ("https://user:pass@example.com/", "https://"), ("http://example.com/", "Plain http"),
])
def test_only_https_without_credentials(url: str, said: str) -> None:
    with pytest.raises(FetchRefused, match=said):
        fetch(url)


def test_odd_methods_are_refused() -> None:
    with pytest.raises(FetchRefused, match="method"):
        fetch("https://example.com/", method="DELETE")
