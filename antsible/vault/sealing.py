"""Sealing: authenticated encryption that binds each ciphertext to where it belongs.

Everything the vault stores is sealed with AES-256-GCM under a 96-bit random nonce. The
associated data names the format, the key that sealed it and the ciphertext's place (which
organization, which secret, which version, what it is), so a sealed value copied anywhere else
fails to open instead of opening as something it is not. See docs/SECURITY.md section 2.
"""

# =============================================================================
# Imports
# =============================================================================

import hashlib
import json
import os

from dataclasses import dataclass

from cryptography.exceptions                     import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


# =============================================================================
# Constants
# =============================================================================

FORMAT      = 1
KEY_BYTES   = 32
NONCE_BYTES = 12
ID_BYTES    = 8
ID_PERSON   = b"antsible-key-id"


# =============================================================================
# Types
# =============================================================================

class SealBroken(Exception):
    """A sealed value did not open: wrong key, wrong place, or altered. Says nothing more."""


@dataclass(frozen=True)
class Sealed:
    """A sealed value: the id of the key that sealed it, its nonce, and the ciphertext."""

    key_id    : str
    nonce     : bytes
    ciphertext: bytes


# =============================================================================
# Helpers
# =============================================================================

def associated(key_id: str, place: tuple[str, ...]) -> bytes:
    """The canonical associated data for a value sealed by ``key_id`` at ``place``."""
    return json.dumps([FORMAT, key_id, *place], separators=(",", ":"),
                      ensure_ascii=True).encode("ascii")


# =============================================================================
# Core Logic
# =============================================================================

def new_key() -> bytearray:
    """A fresh random 256-bit key, in a buffer the caller can overwrite when done."""
    return bytearray(os.urandom(KEY_BYTES))


def key_id(key: bytes | bytearray) -> str:
    """A short public name for a key. It is derived one way, so it reveals nothing of the key."""
    return hashlib.blake2b(bytes(key), digest_size=ID_BYTES, person=ID_PERSON).hexdigest()


def seal(key: bytes | bytearray, plaintext: bytes | bytearray, place: tuple[str, ...]) -> Sealed:
    """Encrypt ``plaintext`` for ``place`` with a fresh nonce."""
    if len(key) != KEY_BYTES:
        raise ValueError("vault keys are 32 bytes")
    name   = key_id(key)
    nonce  = os.urandom(NONCE_BYTES)
    sealed = AESGCM(bytes(key)).encrypt(nonce, bytes(plaintext), associated(name, place))
    return Sealed(name, nonce, sealed)


def unseal(key: bytes | bytearray, sealed: Sealed, place: tuple[str, ...]) -> bytearray:
    """Open a value sealed for ``place``, or raise ``SealBroken``."""
    if len(key) != KEY_BYTES or key_id(key) != sealed.key_id:
        raise SealBroken
    try:
        opened = AESGCM(bytes(key)).decrypt(sealed.nonce, sealed.ciphertext,
                                             associated(sealed.key_id, place))
    except InvalidTag as error:
        raise SealBroken from error
    return bytearray(opened)


def wipe(buffer: bytearray) -> None:
    """Overwrite a buffer that held a key or secret. Best effort: Python may hold other copies."""
    for index in range(len(buffer)):
        buffer[index] = 0
