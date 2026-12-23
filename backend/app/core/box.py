"""Keeps what is a key to something of a customer's and has to be used again: the address of a Slack
channel, the tokens of a GitLab account. Encrypted, bound to the row it belongs to, readable by the
processes that hold CHANNEL_KEY."""

from __future__ import annotations

import base64
import binascii
import json
import os
import uuid

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import settings
from app.core.errors import ServiceUnavailable

_VERSION = "c1"


def is_ready() -> bool:
    return bool(settings.channel_key)


def _cipher() -> AESGCM:
    try:
        return AESGCM(base64.b64decode(settings.channel_key or "", validate=True))
    except (ValueError, binascii.Error):
        raise ServiceUnavailable(
            "This installation of CloudPilot cannot keep connections to other services yet."
        ) from None


def close(owner_id: uuid.UUID, content: dict[str, str]) -> str:
    nonce = os.urandom(12)
    sealed = _cipher().encrypt(nonce, json.dumps(content).encode(), owner_id.bytes)
    return f"{_VERSION}.{base64.b64encode(nonce + sealed).decode()}"


def open_box(owner_id: uuid.UUID, box: str) -> dict[str, str]:
    raw = base64.b64decode(box.removeprefix(f"{_VERSION}."), validate=True)
    try:
        content = _cipher().decrypt(raw[:12], raw[12:], owner_id.bytes)
    except InvalidTag:
        raise ServiceUnavailable(
            "This connection cannot be read any more. Connect it again."
        ) from None
    return dict(json.loads(content))
