"""Values only one server can read. CloudPilot seals a secret with the server's public key as soon
as it arrives and keeps nothing else; the private key never leaves the server (ADR-056)."""

from __future__ import annotations

import base64
import os

from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

VERSION = "cps1"
_INFO = b"cloudpilot sealed value v1"


def _key(shared: bytes, ephemeral: bytes, recipient: bytes) -> bytes:
    return HKDF(algorithm=SHA256(), length=32, salt=ephemeral + recipient, info=_INFO).derive(
        shared
    )


def context_of(environment_id: object, name: str) -> str:
    """What a sealed value belongs to: it does not open under another name or elsewhere."""
    return f"{environment_id}/{name}"


def seal(recipient_key: str, value: str, context: str) -> str:
    recipient = base64.b64decode(recipient_key)
    ephemeral = X25519PrivateKey.generate()
    public = ephemeral.public_key().public_bytes_raw()
    shared = ephemeral.exchange(X25519PublicKey.from_public_bytes(recipient))
    nonce = os.urandom(12)
    sealed = AESGCM(_key(shared, public, recipient)).encrypt(
        nonce, value.encode(), context.encode()
    )
    return f"{VERSION}.{base64.b64encode(public + nonce + sealed).decode()}"


def open_sealed(private_key: bytes, sealed: str, context: str) -> str:
    """What the agent does; here for the tests of both sides."""
    version, _, body = sealed.partition(".")
    if version != VERSION:
        raise ValueError("unknown kind of sealed value")
    raw = base64.b64decode(body)
    own = X25519PrivateKey.from_private_bytes(private_key)
    shared = own.exchange(X25519PublicKey.from_public_bytes(raw[:32]))
    key = _key(shared, raw[:32], own.public_key().public_bytes_raw())
    return AESGCM(key).decrypt(raw[32:44], raw[44:], context.encode()).decode()
