"""Alarms in a customer's AWS account reach us through a topic of theirs (Amazon SNS). A message
counts when Amazon signed it and its topic is the one of an environment we know, in the account
that environment runs in."""

from __future__ import annotations

import base64
import json
import re
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any, Literal

import boto3
import httpx
from botocore import UNSIGNED
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.padding import PKCS1v15
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from cryptography.hazmat.primitives.hashes import SHA256
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import String, cast, select
from sqlalchemy.orm import Session

from app.alerts import state
from app.alerts.kinds import Kind
from app.core.errors import BadRequest, Unauthorized, UpstreamError
from app.models import AWSAccount, Environment
from app.modules.environments.settings import merged

TOPIC = re.compile(r"arn:aws:sns:([a-z0-9-]{5,20}):(\d{12}):cp-([0-9a-f]{8})-alarms")
# cp-1a2b3c4d-cpu-web, as infrastructure/opentofu/modules/alarms names them
_ALARM = re.compile(r"cp-[0-9a-f]{8}-(cpu|memory|storage|errors)-([a-z][a-z0-9-]{0,63})")
_KINDS: dict[str, Kind] = {
    "cpu": "CPU_HIGH",
    "memory": "MEMORY_HIGH",
    "storage": "STORAGE_LOW",
    "errors": "ERRORS_HIGH",
}
_SIGNED = {
    "Notification": ("Message", "MessageId", "Subject", "Timestamp", "TopicArn", "Type"),
    "SubscriptionConfirmation": (
        "Message",
        "MessageId",
        "SubscribeURL",
        "Timestamp",
        "Token",
        "TopicArn",
        "Type",
    ),
}
OLDEST = timedelta(hours=1)


class Message(BaseModel):
    """The envelope of SNS. More fields may come; only signed ones are used."""

    model_config = ConfigDict(extra="ignore")

    Type: Literal["Notification", "SubscriptionConfirmation"]
    MessageId: str = Field(max_length=100)
    TopicArn: str = Field(max_length=300)
    Message: str = Field(max_length=100_000)
    Timestamp: datetime
    SignatureVersion: Literal["2"]  # SHA-256; the topic is made with it
    Signature: str = Field(max_length=1000)
    SigningCertURL: str = Field(max_length=300)
    Subject: str | None = None
    Token: str | None = Field(None, max_length=1000)
    SubscribeURL: str | None = Field(None, max_length=2000)


@lru_cache(maxsize=32)
def _certificate(url: str) -> x509.Certificate:
    answer = httpx.get(url, timeout=5, follow_redirects=False)
    answer.raise_for_status()
    return x509.load_pem_x509_certificate(answer.content)


def _text(raw: dict[str, Any], kind: str) -> bytes:
    parts = [f"{name}\n{raw[name]}\n" for name in _SIGNED[kind] if raw.get(name) is not None]
    return "".join(parts).encode()


def verified(body: bytes) -> Message:
    """The message, if Amazon signed it lately."""
    try:
        raw = json.loads(body)
        message = Message.model_validate(raw)
    except ValueError as exc:
        raise BadRequest("This is not a message of Amazon SNS.") from exc
    topic = TOPIC.fullmatch(message.TopicArn)
    if topic is None:
        raise BadRequest("This topic is not one of CloudPilot's.")
    # the certificate comes from Amazon and from the region of the topic, or it proves nothing
    host = re.escape(f"https://sns.{topic[1]}.amazonaws.com/")
    if not re.match(
        rf"^{host}SimpleNotificationService-[0-9a-f]{{32}}\.pem$", message.SigningCertURL
    ):
        raise Unauthorized("The certificate of this message is not Amazon's.")
    try:
        key = _certificate(message.SigningCertURL).public_key()
        if not isinstance(key, RSAPublicKey):
            raise ValueError("Amazon signs with RSA")
        signature = base64.b64decode(message.Signature)
        key.verify(signature, _text(raw, message.Type), PKCS1v15(), SHA256())
    except httpx.HTTPError as exc:
        raise UpstreamError("Amazon's certificate could not be read. Send it again.") from exc
    except (InvalidSignature, ValueError) as exc:
        raise Unauthorized("The signature of this message is wrong.") from exc
    if datetime.now(UTC) - message.Timestamp > OLDEST:
        raise Unauthorized("This message is too old.")
    return message


def _environment(db: Session, message: Message) -> Environment | None:
    topic = TOPIC.fullmatch(message.TopicArn)
    assert topic is not None  # noqa: S101 - verified before
    return db.scalar(
        select(Environment)
        .join(AWSAccount, AWSAccount.id == Environment.aws_account_id)
        .where(
            AWSAccount.aws_account_id == topic[2],
            cast(Environment.id, String).startswith(topic[3]),
            Environment.archived_at.is_(None),
        )
    )


def _confirm(topic: str, token: str) -> None:
    """Asked at Amazon itself, not at the address in the message."""
    region = topic.split(":")[3]
    sns = boto3.client(
        "sns", region_name=region, config=Config(signature_version=UNSIGNED, read_timeout=10)
    )
    # from then on only the owner of the topic can end the subscription
    sns.confirm_subscription(TopicArn=topic, Token=token, AuthenticateOnUnsubscribe="true")


def take(db: Session, body: bytes) -> None:
    message = verified(body)
    environment = _environment(db, message)
    if environment is None:
        return  # removed meanwhile; Amazon must not repeat it
    if message.Type == "SubscriptionConfirmation":
        try:
            _confirm(message.TopicArn, message.Token or "")
        except (ClientError, BotoCoreError) as exc:
            raise UpstreamError("Amazon did not take the confirmation. Send it again.") from exc
        return
    _alarm(db, environment, message.Message)
    db.commit()


def _alarm(db: Session, environment: Environment, text: str) -> None:
    try:
        alarm = json.loads(text)
        name, now = str(alarm["AlarmName"]), str(alarm["NewStateValue"])
    except (ValueError, KeyError, TypeError):
        return  # somebody else publishes to this topic
    found = _ALARM.fullmatch(name)
    if found is None or now not in {"ALARM", "OK"}:  # INSUFFICIENT_DATA: nothing is known
        return
    wanted = merged(environment.size, environment.settings, {}).alerts  # type: ignore[arg-type]
    if environment.power != "ON":  # it sleeps: a visitor's error is not one of the application
        return
    if not wanted.resources:  # turned off; the alarms go with the next deployment
        return
    state.note(db, environment, _KINDS[found[1]], found[2], wrong=now == "ALARM")
