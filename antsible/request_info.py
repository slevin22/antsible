"""What can be trusted about an incoming request: its client, its encryption, its origin."""

# =============================================================================
# Imports
# =============================================================================

import http.cookies
import ipaddress
import urllib.parse

from dataclasses   import dataclass
from email.message import Message


# =============================================================================
# Constants
# =============================================================================

LOOPBACK_CLIENTS = frozenset({"127.0.0.1", "::1", "::ffff:127.0.0.1"})
LOOPBACK_HOSTS   = frozenset({"localhost", "127.0.0.1", "::1"})
PROXY_HEADERS    = ("X-Forwarded-For", "X-Forwarded-Proto", "Forwarded")
# The local network, for public artifacts' links: private ranges, this machine and link-local
# (named here rather than taken from ipaddress's is_private, which also counts documentation
# and other reserved ranges).
LOCAL_NETWORKS   = tuple(ipaddress.ip_network(network) for network in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8", "169.254.0.0/16",
    "::1/128", "fc00::/7", "fe80::/10"))
SECURE_COOKIE    = "__Host-antsible"
PLAIN_COOKIE     = "antsible"
STATE_COOKIE     = "antsible-oidc"
STATE_SECONDS    = 600


# =============================================================================
# Core Logic
# =============================================================================

@dataclass(frozen=True)
class RequestInfo:
    """Facts about a request, derived in one place so every check agrees."""

    client  : str
    over_tls: bool
    local   : bool
    host    : str
    cookies : dict[str, str]

    @property
    def secure(self) -> bool:
        """Whether passwords and session cookies may travel on this connection."""
        return self.over_tls or self.local

    @property
    def session_cookie(self) -> str:
        """The name of the session cookie on this kind of connection."""
        return SECURE_COOKIE if self.over_tls else PLAIN_COOKIE

    @property
    def session_token(self) -> str | None:
        """The session token the browser sent, if any."""
        return self.cookies.get(self.session_cookie)

    def same_origin(self, origin: str | None) -> bool:
        """Return whether an Origin header names this very site."""
        if not origin:
            return False
        parts = urllib.parse.urlsplit(origin)
        return parts.netloc == self.host and parts.scheme == ("https" if self.over_tls else "http")

    def set_session(self, token: str, seconds: int) -> str:
        """Return a Set-Cookie value that stores or, with zero seconds, removes a session."""
        return self._cookie(self.session_cookie, token, seconds, "/")

    def set_state(self, state: str) -> str:
        """Return a Set-Cookie value tying a provider sign-in to this browser."""
        return self._cookie(STATE_COOKIE, state, STATE_SECONDS if state else 0, "/auth/oidc")

    def _cookie(self, name: str, value: str, seconds: int, path: str) -> str:
        secure = "; Secure" if self.over_tls else ""
        # Lax, because the browser arrives back from an identity provider on another site.
        return f"{name}={value}; Path={path}; Max-Age={seconds}; HttpOnly; SameSite=Lax{secure}"


def read_cookies(header: str | None) -> dict[str, str]:
    """Return the cookies in a header; a malformed header counts as none."""
    jar: http.cookies.SimpleCookie = http.cookies.SimpleCookie()
    try:
        jar.load(header or "")
    except http.cookies.CookieError:
        return {}
    return {name: morsel.value for name, morsel in jar.items()}


def describe(
    peer: str, headers: Message, own_tls: bool, trusted_proxies: list[str],
) -> RequestInfo:
    """Work out what can be trusted about a request.

    Forwarding headers count only from a configured proxy. A plain request counts as local
    only when it comes from this machine, carries no sign of a proxy, and was addressed to a
    local name, which a web page elsewhere cannot arrange.
    """
    host     = headers.get("Host", "")
    hostname = urllib.parse.urlsplit(f"//{host}").hostname or ""
    client   = peer
    over_tls = own_tls
    local    = (peer in LOOPBACK_CLIENTS and hostname in LOOPBACK_HOSTS
                and not any(name in headers for name in PROXY_HEADERS))

    if peer in trusted_proxies:
        client   = headers.get("X-Forwarded-For", peer).split(",")[-1].strip()
        over_tls = own_tls or headers.get("X-Forwarded-Proto", "").lower() == "https"
    return RequestInfo(client, over_tls, local, host, read_cookies(headers.get("Cookie")))


def on_local_network(info: RequestInfo, peer: str, headers: Message,
                     trusted_proxies: list[str]) -> bool:
    """Whether a request comes from the local network: a private address (10/8, 172.16/12,
    192.168/16, fc00::/7), this machine, or a link-local one. A request relayed by a proxy that
    is not trusted (it carries forwarding headers) does not count, since where it really came
    from cannot be known: list the proxy in trusted_proxies, which then says."""
    if peer not in trusted_proxies and any(name in headers for name in PROXY_HEADERS):
        return False
    try:
        address = ipaddress.ip_address(info.client.strip("[]"))
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    return any(address in network for network in LOCAL_NETWORKS)

