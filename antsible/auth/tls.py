"""A self-signed certificate, so Antsible speaks HTTPS from its first start. Made once, kept in
the configuration folder (the key readable only by the server's user), and used until a real
certificate is set under Server settings, HTTPS. It names this host: its names, localhost, and
its addresses, so a browser's warning is the only thing standing between people and it."""

# =============================================================================
# Imports
# =============================================================================

import datetime
import ipaddress
import os
import socket

from pathlib import Path

from cryptography                              import x509
from cryptography.hazmat.primitives            import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid                     import NameOID


# =============================================================================
# Constants
# =============================================================================

FOLDER      = "tls"
CERTIFICATE = "self-signed-certificate.pem"
KEY         = "self-signed-key.pem"
VALID_DAYS  = 825


# =============================================================================
# Helpers
# =============================================================================

def _names() -> tuple[list[str], list[ipaddress.IPv4Address | ipaddress.IPv6Address]]:
    """This host's names and addresses, as people are likely to reach it."""
    names = {"localhost", socket.gethostname(), socket.getfqdn()}
    addresses: set[ipaddress.IPv4Address | ipaddress.IPv6Address] = {
        ipaddress.ip_address("127.0.0.1"), ipaddress.ip_address("::1")}
    for name in list(names):
        try:
            for *_, place in socket.getaddrinfo(name, None):
                addresses.add(ipaddress.ip_address(str(place[0]).split("%")[0]))
        except (OSError, ValueError):
            continue
    kept = sorted(name for name in names if name and not name.startswith("."))
    return kept, sorted(addresses, key=str)


# =============================================================================
# Core Logic
# =============================================================================

def self_signed(folder: Path) -> tuple[Path, Path]:
    """The self-signed certificate and key in ``folder``/tls, made when they are not there."""
    place       = folder / FOLDER
    certificate = place / CERTIFICATE
    key_file    = place / KEY
    if certificate.is_file() and key_file.is_file():
        return certificate, key_file
    place.mkdir(mode=0o700, parents=True, exist_ok=True)
    private = ec.generate_private_key(ec.SECP256R1())
    names, addresses = _names()
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, names[0] if names else "antsible"),
                         x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Antsible (self-signed)")])
    now = datetime.datetime.now(datetime.timezone.utc)
    built = (x509.CertificateBuilder()
             .subject_name(subject).issuer_name(subject)
             .public_key(private.public_key())
             .serial_number(x509.random_serial_number())
             .not_valid_before(now - datetime.timedelta(minutes=5))
             .not_valid_after(now + datetime.timedelta(days=VALID_DAYS))
             .add_extension(x509.SubjectAlternativeName(
                 [*(x509.DNSName(name) for name in names),
                  *(x509.IPAddress(address) for address in addresses)]), critical=False)
             .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
             .sign(private, hashes.SHA256()))
    descriptor = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "wb") as out:
        out.write(private.private_bytes(serialization.Encoding.PEM,
                                        serialization.PrivateFormat.PKCS8,
                                        serialization.NoEncryption()))
    certificate.write_bytes(built.public_bytes(serialization.Encoding.PEM))
    return certificate, key_file


__all__ = ["self_signed"]
