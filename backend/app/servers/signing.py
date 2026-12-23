"""Who speaks. A server signs every request with the key it made when it joined. CloudPilot signs
every order; only the deploy runner can do that, so whoever controls the API can hold an order back
but not write one.

The runner's key is in AWS KMS, where it can be used and not be read. ``AGENT_SIGNING_KEY`` names
it. Two names mean that the key is being changed: the first one signs from now on, and the others
sign as well until every server has heard of it (ADR-079). Without AWS, as in development, a key is
the text that ``python -m app.servers.signing`` prints."""

from __future__ import annotations

import base64
import binascii
import functools
import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import SigningHandover

CLOCK_SKEW_S = 300
# what a signature is about stands in what is signed: one for a key is never one for an order
ORDER, HANDOVER = "cloudpilot order 1", "cloudpilot key 1"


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


def name_of(public_key: str) -> str:
    """How a server and CloudPilot call a key: the beginning of its fingerprint."""
    return hashlib.sha256(base64.b64decode(public_key)).hexdigest()[:16]


@dataclass(frozen=True)
class Signer:
    public_key: str  # SubjectPublicKeyInfo in base64, as AWS writes it
    sign_digest: Callable[[bytes], bytes]

    @property
    def name(self) -> str:
        return name_of(self.public_key)

    def sign(self, about: str, text: str) -> str:
        digest = hashlib.sha256(f"{about}\n{text}".encode()).digest()
        return base64.b64encode(self.sign_digest(digest)).decode()


@functools.cache
def _signer(key: str) -> Signer:
    if key.startswith("arn:"):
        return _in_kms(key)
    own = serialization.load_der_private_key(base64.b64decode(key), None)
    if not isinstance(own, ec.EllipticCurvePrivateKey):
        raise ValueError("AGENT_SIGNING_KEY is not a key for signing orders.")
    return Signer(
        _written(own.public_key()),
        lambda digest: own.sign(digest, ec.ECDSA(utils.Prehashed(hashes.SHA256()))),
    )


def _in_kms(arn: str) -> Signer:
    from app.deploy import aws  # only the runner has a use for it

    kms = aws.client(aws.own_session(), "kms", region=arn.split(":")[3])
    public = base64.b64encode(kms.get_public_key(KeyId=arn)["PublicKey"]).decode()

    def sign_digest(digest: bytes) -> bytes:
        answer = kms.sign(
            KeyId=arn, Message=digest, MessageType="DIGEST", SigningAlgorithm="ECDSA_SHA_256"
        )
        return bytes(answer["Signature"])

    return Signer(public, sign_digest)


def _signers() -> list[Signer]:
    keys = (key.strip() for key in (settings.agent_signing_key or "").split(","))
    return [_signer(key) for key in keys if key]


def can_sign() -> bool:
    return bool(settings.agent_signing_key)


def sign(text: str) -> dict[str, str]:
    """Signatures of an order by the name of the key: a server looks for the one it trusts."""
    signers = _signers()
    if not signers:
        raise RuntimeError("AGENT_SIGNING_KEY is not set in this process.")
    return {signer.name: signer.sign(ORDER, text) for signer in signers}


def announce(db: Session) -> None:
    """The runner does this when it starts. Each older key says which one follows it; the API
    passes that on to servers that still trust the older one, however late they come back."""
    signers = _signers()
    if not signers:
        return
    newest, *older = signers
    if newest.public_key != settings.agent_signing_public_key:
        raise RuntimeError(
            "AGENT_SIGNING_PUBLIC_KEY does not belong to the first key in AGENT_SIGNING_KEY: "
            "servers that join would refuse every order."
        )
    for signer in older:
        db.execute(
            insert(SigningHandover)
            .values(
                from_key=signer.name,
                public_key=newest.public_key,
                signature=signer.sign(HANDOVER, newest.public_key),
            )
            .on_conflict_do_nothing(index_elements=["from_key"])
        )
    db.commit()


def _written(key: ec.EllipticCurvePublicKey) -> str:
    form = serialization.PublicFormat.SubjectPublicKeyInfo
    return base64.b64encode(key.public_bytes(serialization.Encoding.DER, form)).decode()


def new_keys() -> tuple[str, str]:
    """(private, public) for AGENT_SIGNING_KEY and AGENT_SIGNING_PUBLIC_KEY without AWS."""
    key = ec.generate_private_key(ec.SECP256R1())
    private = key.private_bytes(
        serialization.Encoding.DER,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    return base64.b64encode(private).decode(), _written(key.public_key())


if __name__ == "__main__":  # python -m app.servers.signing
    private, public = new_keys()
    print(f"AGENT_SIGNING_KEY={private}\nAGENT_SIGNING_PUBLIC_KEY={public}")
