"""Hashing, keys, addresses and digital signatures.

Bapicoin uses Ed25519 signatures (the same family used by Solana, Cardano,
SSH keys, ...). A wallet is just a private key. From it we derive:

    private key  ->  public key  ->  address

Only the owner of the private key can sign a transaction that spends coins
from the matching address, and anybody can check that signature using the
public key that is published inside the transaction.
"""

import hashlib
import json

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

ADDRESS_PREFIX = "bapi"
ADDRESS_HASH_LENGTH = 40  # hex characters = 20 bytes, like Bitcoin/Ethereum
HEX_DIGITS = set("0123456789abcdef")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_json(obj) -> bytes:
    """Serialize ``obj`` the same way on every machine.

    Hashes and signatures must be computed over *exactly* the same bytes on
    every node, so keys are sorted and no optional whitespace is used.
    """
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")


def is_hex(value, length: int) -> bool:
    return isinstance(value, str) and len(value) == length and set(value) <= HEX_DIGITS


def generate_private_key() -> str:
    """Return a new random private key as 64 hex characters."""
    key = Ed25519PrivateKey.generate()
    raw = key.private_bytes(
        serialization.Encoding.Raw,
        serialization.PrivateFormat.Raw,
        serialization.NoEncryption(),
    )
    return raw.hex()


def _private_key(private_key_hex: str) -> Ed25519PrivateKey:
    return Ed25519PrivateKey.from_private_bytes(bytes.fromhex(private_key_hex))


def public_key_from_private(private_key_hex: str) -> str:
    public = _private_key(private_key_hex).public_key()
    raw = public.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return raw.hex()


def address_from_public_key(public_key_hex: str) -> str:
    """An address is a short fingerprint of the public key."""
    digest = sha256_hex(bytes.fromhex(public_key_hex))
    return ADDRESS_PREFIX + digest[:ADDRESS_HASH_LENGTH]


def address_from_private_key(private_key_hex: str) -> str:
    return address_from_public_key(public_key_from_private(private_key_hex))


def is_valid_address(address) -> bool:
    return (
        isinstance(address, str)
        and address.startswith(ADDRESS_PREFIX)
        and is_hex(address[len(ADDRESS_PREFIX):], ADDRESS_HASH_LENGTH)
    )


def sign(private_key_hex: str, message: bytes) -> str:
    return _private_key(private_key_hex).sign(message).hex()


def verify(public_key_hex: str, message: bytes, signature_hex: str) -> bool:
    """Return True only if ``signature_hex`` was made by the matching private key."""
    if not is_hex(public_key_hex, 64) or not is_hex(signature_hex, 128):
        return False
    try:
        public = Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key_hex))
        public.verify(bytes.fromhex(signature_hex), message)
        return True
    except (InvalidSignature, ValueError):
        return False
