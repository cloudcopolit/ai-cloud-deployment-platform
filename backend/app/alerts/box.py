"""Keeps the address of a channel, which is a key to somebody's Slack or service: encrypted, bound
to its channel, readable by the processes that hold CHANNEL_KEY."""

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
            "This installation of CloudPilot cannot keep addresses of channels yet."
        ) from None


def close(channel_id: uuid.UUID, content: dict[str, str]) -> str:
    nonce = os.urandom(12)
    sealed = _cipher().encrypt(nonce, json.dumps(content).encode(), channel_id.bytes)
    return f"{_VERSION}.{base64.b64encode(nonce + sealed).decode()}"


def open_box(channel_id: uuid.UUID, box: str) -> dict[str, str]:
    raw = base64.b64decode(box.removeprefix(f"{_VERSION}."), validate=True)
    try:
        content = _cipher().decrypt(raw[:12], raw[12:], channel_id.bytes)
    except InvalidTag:
        raise ServiceUnavailable("The address of this channel cannot be read any more.") from None
    return dict(json.loads(content))
