"""Tests for request_info: which requests come from the local network."""

from email.message import Message

from antsible.request_info import describe, on_local_network


def test_only_the_local_network_counts_as_local_for_public_links() -> None:
    def check(peer: str, forwarded: str = "", trusted: tuple[str, ...] = ()) -> bool:
        headers = Message()
        if forwarded:
            headers["X-Forwarded-For"] = forwarded
        info = describe(peer, headers, False, list(trusted))
        return on_local_network(info, peer, headers, list(trusted))
    for peer in ("10.1.2.3", "172.20.0.5", "192.168.1.9", "127.0.0.1", "::1", "fd00::5",
                 "fe80::1", "::ffff:192.168.1.9"):
        assert check(peer), peer
    for peer in ("8.8.8.8", "2001:4860::8888", "100.64.0.1", "::ffff:8.8.8.8"):
        assert not check(peer), peer
    # A proxy it is not told to trust: where the request came from cannot be known.
    assert not check("192.168.1.2", forwarded="203.0.113.9")
    # A trusted proxy says where: from outside, no; from the local network, yes.
    assert not check("192.168.1.2", forwarded="203.0.113.9", trusted=("192.168.1.2",))
    assert check("192.168.1.2", forwarded="192.168.1.50", trusted=("192.168.1.2",))
