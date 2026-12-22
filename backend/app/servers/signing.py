"""Who speaks. A server signs every request with the key it made when it joined. CloudPilot signs
every order; the private key of that is only in the deploy runner, so whoever controls the API can
hold an order back but not write one."""

from __future__ import annotations

import base64
import binascii
import hashlib
from datetime import UTC, datetime

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from app.core.config import settings

CLOCK_SKEW_S = 300


def request_text(method: str, target: str, at: str, body: bytes) -> bytes:
    """What a server signs. ``target`` is the path with its query."""
    return f"{method}\n{target}\n{at}\n{hashlib.sha256(body).hexdigest()}".encode()


def is_from(
    public_key: str, signature: str, *, method: str, target: str, at: str, body: bytes
) -> bool:
    """Whether the holder of the key sent this just now."""
    try:
        age = abs(datetime.now(UTC).timestamp() - int(at))
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key))
        key.verify(base64.b64decode(signature), request_text(method, target, at, body))
    except (ValueError, binascii.Error, InvalidSignature):
        return False
    return age <= CLOCK_SKEW_S


def _signer() -> Ed25519PrivateKey | None:
    key = settings.agent_signing_key
    return Ed25519PrivateKey.from_private_bytes(base64.b64decode(key)) if key else None


def can_sign() -> bool:
    return bool(settings.agent_signing_key)


def sign(text: str) -> str:
    signer = _signer()
    if signer is None:
        raise RuntimeError("AGENT_SIGNING_KEY is not set in this process.")
    return base64.b64encode(signer.sign(text.encode())).decode()


def new_keys() -> tuple[str, str]:
    """(private, public) for AGENT_SIGNING_KEY and AGENT_SIGNING_PUBLIC_KEY."""
    key = Ed25519PrivateKey.generate()
    return (
        base64.b64encode(key.private_bytes_raw()).decode(),
        base64.b64encode(key.public_key().public_bytes_raw()).decode(),
    )


if __name__ == "__main__":  # python -m app.servers.signing
    private, public = new_keys()
    print(f"AGENT_SIGNING_KEY={private}\nAGENT_SIGNING_PUBLIC_KEY={public}")
