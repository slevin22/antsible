"""Every request Antsible makes to an address someone wrote (a workflow's webhook, a survey's
option list), checked against server-side request forgery (docs/SECURITY.md, section 8).

The host is resolved once, every address it resolves to is checked (only globally routable
addresses: no private, shared (100.64.0.0/10), loopback, link-local, multicast, reserved or
cloud-metadata address, unless the organization allows that
host by name), and the connection is made to the checked address, so a second lookup cannot
point it elsewhere. HTTPS is verified against the system's certificates; plain HTTP is only for
hosts the organization allows. Redirects are not followed; answers are capped in size, and the
whole request in time.
"""

# =============================================================================
# Imports
# =============================================================================

import http.client
import ipaddress
import json
import socket
import ssl
import threading
import urllib.parse

from dataclasses import dataclass, field
from typing      import Any


# =============================================================================
# Constants
# =============================================================================

TIMEOUT_S   = 10
MAX_BYTES   = 2 * 1024 * 1024
USER_AGENT  = "Antsible"
METADATA    = frozenset({ipaddress.ip_address("169.254.169.254"),
                         ipaddress.ip_address("fd00:ec2::254")})
METHODS     = frozenset({"GET", "POST", "PUT", "PATCH"})


# =============================================================================
# Types
# =============================================================================

class FetchRefused(Exception):
    """The request was not made, or failed. The message is safe to show."""


@dataclass(frozen=True)
class Answer:
    """What the server said."""

    status : int
    body   : bytes
    headers: dict[str, str] = field(default_factory=dict)

    def json(self) -> Any:
        """The body as JSON, or FetchRefused."""
        try:
            return json.loads(self.body)
        except ValueError as error:
            raise FetchRefused("The answer was not JSON.") from error


# =============================================================================
# Helpers
# =============================================================================

def _public(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if address in METADATA:
        return False
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        return _public(address.ipv4_mapped)
    # Only globally routable addresses: is_global also leaves out shared address space
    # (100.64.0.0/10: carrier-grade NAT, Tailscale, some clouds' metadata), which is_private
    # does not.
    return address.is_global and not (address.is_multicast or address.is_reserved)


def resolve(host: str, port: int, allowed: frozenset[str]) -> str:
    """The address to connect to: the first the host resolves to, when every one is fine."""
    try:
        found = {str(item[4][0]) for item in socket.getaddrinfo(host, port,
                                                                 type=socket.SOCK_STREAM)}
    except OSError as error:
        raise FetchRefused(f"{host} could not be found.") from error
    addresses = sorted(ipaddress.ip_address(item.split("%")[0]) for item in found)
    if not addresses:
        raise FetchRefused(f"{host} could not be found.")
    if host.lower() not in allowed and not all(_public(address) for address in addresses):
        raise FetchRefused(f"{host} is an internal address; the organization's administrators "
                           f"may allow it in org.yml (outbound: hosts).")
    return str(addresses[0])


class _Pinned(http.client.HTTPSConnection):
    """HTTPS to an address already checked, verifying the certificate for the host's name."""

    def __init__(self, host: str, address: str, port: int) -> None:
        super().__init__(host, port, timeout=TIMEOUT_S, context=ssl.create_default_context())
        self._address = address

    def connect(self) -> None:
        raw = socket.create_connection((self._address, self.port), self.timeout)
        self.sock = self._context.wrap_socket(raw, server_hostname=self.host)  # type: ignore[attr-defined]


class _PinnedPlain(http.client.HTTPConnection):
    """Plain HTTP to an address already checked (allowed hosts only)."""

    def __init__(self, host: str, address: str, port: int) -> None:
        super().__init__(host, port, timeout=TIMEOUT_S)
        self._address = address

    def connect(self) -> None:
        self.sock = socket.create_connection((self._address, self.port), self.timeout)


# =============================================================================
# Core Logic
# =============================================================================

def fetch(url: str, *, method: str = "GET", body: bytes | None = None,
          headers: dict[str, str] | None = None, allowed: frozenset[str] = frozenset(),
          ) -> Answer:
    """Make one checked request. Raises FetchRefused, with a message safe to show."""
    parts = urllib.parse.urlsplit(url)
    host  = (parts.hostname or "").lower()
    if method not in METHODS:
        raise FetchRefused(f"{method} is not a method Antsible sends.")
    if parts.scheme not in ("https", "http") or not host or parts.username or parts.password:
        raise FetchRefused("Give an https:// address, without a name or password in it.")
    if parts.scheme == "http" and host not in allowed:
        raise FetchRefused("Plain http:// is only for hosts the organization allows; use https.")
    port    = parts.port or (443 if parts.scheme == "https" else 80)
    address = resolve(host, port, allowed)
    path    = urllib.parse.urlunsplit(("", "", parts.path or "/", parts.query, ""))
    connection: http.client.HTTPConnection = (_Pinned(host, address, port)
                                              if parts.scheme == "https"
                                              else _PinnedPlain(host, address, port))
    sent = {"User-Agent": USER_AGENT, "Accept": "*/*", **(headers or {})}
    # The time limit is for the whole request: a server answering a byte at a time would pass
    # every per-read timeout. When it runs out, the socket is shut, which ends any read.
    out_of_time = threading.Event()

    def cut_off() -> None:
        out_of_time.set()
        if connection.sock is not None:
            try:
                connection.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    timer = threading.Timer(TIMEOUT_S, cut_off)
    timer.daemon = True
    timer.start()
    try:
        connection.request(method, path, body=body, headers=sent)
        reply = connection.getresponse()
        data  = reply.read(MAX_BYTES + 1)
    except (OSError, http.client.HTTPException, ssl.SSLError) as error:
        if out_of_time.is_set():
            raise FetchRefused(f"{host} took longer than {TIMEOUT_S} seconds.") from error
        raise FetchRefused(f"{host} could not be reached: {type(error).__name__}.") from error
    finally:
        timer.cancel()
        connection.close()
    if out_of_time.is_set():
        raise FetchRefused(f"{host} took longer than {TIMEOUT_S} seconds.")
    if len(data) > MAX_BYTES:
        raise FetchRefused(f"{host}'s answer was larger than 2 MiB.")
    if 300 <= reply.status < 400:
        raise FetchRefused(f"{host} answered with a redirect, which is not followed.")
    return Answer(reply.status, data, {name.lower(): value for name, value in reply.getheaders()})
