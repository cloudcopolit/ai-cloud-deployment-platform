"""Who a run on GitHub Actions is, as GitHub signs it (OpenID Connect). Nothing secret is stored on
either side: the token is made for one job, for this installation, and lives for minutes."""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import Any

import httpx
import jwt

from app.core.config import settings
from app.core.errors import Unauthorized, UpstreamError

logger = logging.getLogger("cloudpilot.github")
ISSUER = "https://token.actions.githubusercontent.com"
KEEP_KEYS_S, ASK_AGAIN_S = 3600.0, 30.0


@dataclass(frozen=True)
class Run:
    repository_id: str
    repository: str  # owner/name
    ref: str  # refs/heads/main
    sha: str
    environment: str | None  # on GitHub, when the job names one
    actor: str | None
    run_id: str


class Keys:
    """GitHub's public keys. Asked for again when a token names one that is new."""

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        self._transport, self._lock = transport, threading.Lock()
        self._found: dict[str, jwt.PyJWK] = {}
        self._at = float("-inf")

    def _fetch(self) -> None:
        try:
            with httpx.Client(timeout=10, transport=self._transport) as client:
                answer = client.get(f"{ISSUER}/.well-known/jwks").raise_for_status().json()
        except (httpx.HTTPError, ValueError) as exc:
            raise UpstreamError("GitHub's keys could not be read. Try again in a minute.") from exc
        self._found = {key.key_id: key for key in jwt.PyJWKSet.from_dict(answer).keys if key.key_id}
        self._at = time.monotonic()

    def get(self, key_id: str) -> jwt.PyJWK | None:
        with self._lock:
            age = time.monotonic() - self._at
            if age > KEEP_KEYS_S or (key_id not in self._found and age > ASK_AGAIN_S):
                self._fetch()
            return self._found.get(key_id)


keys = Keys()


def who(token: str) -> Run:
    """Raises Unauthorized unless GitHub signed it for this installation, now."""
    try:
        key = keys.get(str(jwt.get_unverified_header(token).get("kid")))
        if key is None:
            raise Unauthorized("GitHub does not know the key of this token.")
        claims: dict[str, Any] = jwt.decode(
            token,
            key.key,
            algorithms=["RS256"],  # never what the token itself asks for
            audience=settings.api_url.rstrip("/"),
            issuer=ISSUER,
            leeway=30,
            options={"require": ["exp", "iat", "nbf", "aud", "iss", "repository_id", "ref"]},
        )
    except jwt.InvalidAudienceError:
        raise Unauthorized(
            f"This token was made for somebody else. Ask GitHub for one for {settings.api_url}."
        ) from None
    except jwt.ExpiredSignatureError:
        raise Unauthorized(
            "GitHub's token has expired. Ask for it in the step that uses it."
        ) from None
    except jwt.PyJWTError:
        raise Unauthorized("This is not a token of GitHub Actions.") from None
    return Run(
        repository_id=str(claims["repository_id"]),
        repository=str(claims.get("repository") or ""),
        ref=str(claims["ref"]),
        sha=str(claims.get("sha") or ""),
        environment=claims.get("environment") or None,
        actor=claims.get("actor") or None,
        run_id=str(claims.get("run_id") or ""),
    )
