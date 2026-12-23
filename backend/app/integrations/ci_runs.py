"""Who a run on GitHub Actions or GitLab CI is, as its host signs it (OpenID Connect). Nothing
secret is stored on either side: the token is made for one job, for this installation, and lives
for minutes."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any

import httpx
import jwt

from app.core.config import settings
from app.core.errors import Unauthorized, UpstreamError
from app.integrations.code import Host

ISSUER = "https://token.actions.githubusercontent.com"
KEEP_KEYS_S, ASK_AGAIN_S = 3600.0, 30.0


@dataclass(frozen=True)
class Run:
    host: Host
    repository_id: str
    repository: str  # owner/name
    ref: str  # refs/heads/main
    sha: str
    environment: str | None  # there, when the job names one
    actor: str | None
    run_id: str


class Keys:
    """The public keys of a host. Asked for again when a token names one that is new."""

    def __init__(self, url: str, transport: httpx.BaseTransport | None = None) -> None:
        self._url, self._transport, self._lock = url, transport, threading.Lock()
        self._found: dict[str, jwt.PyJWK] = {}
        self._at = float("-inf")

    def _fetch(self) -> None:
        try:
            with httpx.Client(timeout=10, transport=self._transport) as client:
                answer = client.get(self._url).raise_for_status().json()
        except (httpx.HTTPError, ValueError) as exc:
            raise UpstreamError(
                "The keys of GitHub or GitLab could not be read. Try again in a minute."
            ) from exc
        self._found = {key.key_id: key for key in jwt.PyJWKSet.from_dict(answer).keys if key.key_id}
        self._at = time.monotonic()

    def known(self, key_id: str) -> jwt.PyJWK | None:
        """Without asking the host."""
        with self._lock:
            fresh = time.monotonic() - self._at <= KEEP_KEYS_S
            return self._found.get(key_id) if fresh else None

    def get(self, key_id: str) -> jwt.PyJWK | None:
        with self._lock:
            age = time.monotonic() - self._at
            if age > KEEP_KEYS_S or (key_id not in self._found and age > ASK_AGAIN_S):
                self._fetch()
            return self._found.get(key_id)


keys: dict[Host, Keys] = {
    "GITHUB": Keys(f"{ISSUER}/.well-known/jwks"),
    "GITLAB": Keys(f"{settings.gitlab_url.rstrip('/')}/oauth/discovery/keys"),
}


def _signer_of(token: str) -> tuple[Host, jwt.PyJWK]:
    """Whose key it is signed with decides which host it is from, not what it says of itself."""
    key_id = str(jwt.get_unverified_header(token).get("kid"))
    for host, kept in keys.items():
        if key := kept.known(key_id):
            return host, key
    silent: UpstreamError | None = None
    for host, kept in keys.items():
        try:
            key = kept.get(key_id)
        except UpstreamError as exc:  # the other one may know it
            silent = exc
            continue
        if key:
            return host, key
    raise silent or Unauthorized("Nobody knows the key this token is signed with.")


def _issuers(host: Host) -> list[str]:
    gitlab = settings.gitlab_url.rstrip("/")
    return [ISSUER] if host == "GITHUB" else [gitlab, gitlab.removeprefix("https://")]


def _run(host: Host, claims: dict[str, Any]) -> Run:
    def said(name: str) -> str | None:
        return str(claims[name]) if claims.get(name) else None

    if host == "GITLAB":
        # a merge request of a fork runs as the fork's project, so it is not the trusted one
        return Run(
            host=host,
            repository_id=str(claims["project_id"]),
            repository=said("project_path") or "",
            ref=str(claims["ref_path"]),
            sha=said("sha") or "",
            environment=said("environment"),
            actor=said("user_login"),
            run_id=said("pipeline_id") or "",
        )
    return Run(
        host=host,
        repository_id=str(claims["repository_id"]),
        repository=said("repository") or "",
        ref=str(claims["ref"]),
        sha=said("sha") or "",
        environment=said("environment"),
        actor=said("actor"),
        run_id=said("run_id") or "",
    )


NEEDED: dict[Host, list[str]] = {
    "GITHUB": ["exp", "iat", "nbf", "aud", "iss", "repository_id", "ref"],
    "GITLAB": ["exp", "iat", "nbf", "aud", "iss", "project_id", "ref_path"],
}


def who(token: str) -> Run:
    """Raises Unauthorized unless GitHub or GitLab signed it for this installation, now."""
    try:
        host, key = _signer_of(token)
        claims: dict[str, Any] = jwt.decode(
            token,
            key.key,
            algorithms=["RS256"],  # never what the token itself asks for
            audience=settings.api_url.rstrip("/"),
            issuer=_issuers(host),
            leeway=30,
            options={"require": NEEDED[host]},
        )
    except jwt.InvalidAudienceError:
        raise Unauthorized(
            f"This token was made for somebody else. Ask for one for {settings.api_url}."
        ) from None
    except jwt.ExpiredSignatureError:
        raise Unauthorized("This token has expired. Ask for it in the step that uses it.") from None
    except jwt.PyJWTError:
        raise Unauthorized("This is not a token of GitHub Actions or GitLab CI.") from None
    return _run(host, claims)
