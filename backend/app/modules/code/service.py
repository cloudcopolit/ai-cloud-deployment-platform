"""Accounts at GitLab that members connected (ADR-083). One belongs to a person and a team:
CloudPilot reads with it what that person can read, only for repositories that person chose, and
it ends when they leave. Its tokens are kept encrypted, because GitLab has nothing like an app that
is installed on a repository."""

from __future__ import annotations

import base64
import hashlib
import logging
import secrets
import uuid
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx
from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import audit, box
from app.core.config import settings
from app.core.errors import (
    BadRequest,
    CloudPilotError,
    Conflict,
    Forbidden,
    HostUnauthorized,
    NotFound,
    ServiceUnavailable,
    UpstreamError,
)
from app.core.one_time_secrets import digest
from app.core.permissions import require
from app.db.session import SessionLocal
from app.integrations.gitlab import GitLabClient
from app.models import CodeConnection, Repository, User
from app.modules.code.schemas import CodeAccess, ConnectionRead, ConnectStart, RemoteProject

logger = logging.getLogger("cloudpilot.code")

HOST = "GITLAB"
RENEW_BEFORE = timedelta(minutes=5)
# what travels through GitLab and back is sealed for this and nothing else
_STATE = uuid.UUID("0d1a4a35-6f0b-4b0b-8a86-1a4f0a7f2b0e")
ENDED = "Connect GitLab again: the connection this repository was read with has ended."

# replaced in tests
transport: httpx.BaseTransport | None = None
own_session: Callable[[], AbstractContextManager[Session]] = SessionLocal


def _now() -> datetime:
    return datetime.now(UTC)


def is_ready() -> bool:
    return bool(settings.gitlab_client_id and settings.gitlab_client_secret and box.is_ready())


def _alive() -> Any:
    return CodeConnection.ended_at.is_(None)


# ───────────────────────── GitLab's own sign-in ─────────────────────────
def challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


def authorize_url(*, callback: str, scope: str, state: str, verifier: str) -> str:
    query = {
        "client_id": settings.gitlab_client_id,
        "redirect_uri": callback,
        "response_type": "code",
        "scope": scope,
        "state": state,
        "code_challenge": challenge(verifier),
        "code_challenge_method": "S256",
    }
    return f"{settings.gitlab_url.rstrip('/')}/oauth/authorize?{urlencode(query)}"


def exchange(**grant: str) -> dict[str, Any]:
    """Tokens for a code, or for the token of the time before."""
    try:
        with httpx.Client(timeout=15, transport=transport) as http:
            answer = http.post(
                f"{settings.gitlab_url.rstrip('/')}/oauth/token",
                data={
                    "client_id": settings.gitlab_client_id,
                    "client_secret": settings.gitlab_client_secret,
                    **grant,
                },
            )
    except httpx.HTTPError as exc:
        raise UpstreamError("GitLab is not reachable right now. Try again later.") from exc
    if answer.status_code >= 500 or answer.status_code == 429:
        raise UpstreamError("GitLab is busy. Try again in a minute.")
    if answer.status_code >= 400:
        raise HostUnauthorized("GitLab did not accept the connection. Connect it again.")
    return dict(answer.json())


def client_with(token: Callable[[], str] | None, *, writes: bool = False) -> GitLabClient:
    return GitLabClient(
        url=settings.gitlab_url,
        token=token,
        writes=writes,
        max_archive=settings.source_archive_max_mb * 10**6,
        transport=transport,
    )


# ───────────────────────── connecting ─────────────────────────
def _callback() -> str:
    return f"{settings.api_url.rstrip('/')}/gitlab/callback"


def start(db: Session, team_id: uuid.UUID, user: User, data: ConnectStart) -> str:
    """Where the browser goes. GitLab asks the person, and sends them back."""
    require(db, user, team_id, "connections")
    if not is_ready():
        raise ServiceUnavailable("GitLab is not set up on this installation of CloudPilot.")
    verifier = secrets.token_urlsafe(48)
    state = box.close(
        _STATE,
        {
            "user": str(user.id),
            "team": str(team_id),
            "project": str(data.project_id) if data.project_id else "",
            "writes": "yes" if data.writes else "",
            "verifier": verifier,
            "until": (_now() + timedelta(minutes=10)).isoformat(),
        },
    )
    # `api` is everything the person may do. Reading is enough until they want more than that.
    scope = "api" if data.writes else "read_api"
    return authorize_url(callback=_callback(), scope=scope, state=state, verifier=verifier)


def finish(db: Session, user: User, code: str, state: str, request: Request | None = None) -> str:
    """The page to go on with."""
    try:
        asked = box.open_box(_STATE, state)
    except (ValueError, ServiceUnavailable) as exc:
        raise BadRequest("GitLab sent something back that we did not ask for.") from exc
    if datetime.fromisoformat(asked["until"]) < _now():
        raise BadRequest("This took too long. Start again.")
    if asked["user"] != str(user.id):  # somebody else's link must not connect their account here
        raise Forbidden("Somebody else started this.")
    team_id = uuid.UUID(asked["team"])
    require(db, user, team_id, "connections")
    got = exchange(
        grant_type="authorization_code",
        code=code,
        redirect_uri=_callback(),
        code_verifier=asked["verifier"],
    )
    account = client_with(lambda: str(got["access_token"])).me()
    row = mine(db, team_id, user)
    if row is not None and row.account_id != str(account["id"]):
        raise Conflict(
            f"You connected {row.account_name} for this team. Disconnect it first; its "
            "repositories need to be connected again with the other account."
        )
    if row is None:
        row = CodeConnection(id=uuid.uuid4(), team_id=team_id, user_id=user.id, host=HOST)
        db.add(row)
    elif row.writes and not asked["writes"]:
        _stop_listening(db, row)  # while CloudPilot still may
    row.account_id, row.account_name = str(account["id"]), str(account["username"])[:255]
    row.writes = bool(asked["writes"])
    _keep(row, got)
    if row.writes:
        client = client_of(row)
        for repository in _read_with(db, row):
            listen(client, repository)
    _note(db, row, user, request, "CODE_CONNECTED")
    db.commit()
    if project := asked["project"]:
        return f"/projects/{uuid.UUID(project)}"
    return f"/team/{team_id}?tab=members"


def _keep(row: CodeConnection, got: dict[str, Any]) -> None:
    row.box = box.close(
        row.id, {"access": str(got["access_token"]), "refresh": str(got["refresh_token"])}
    )
    row.expires_at = _now() + timedelta(seconds=int(got.get("expires_in") or 7200))


def _note(
    db: Session, row: CodeConnection, user: User, request: Request | None, action: str
) -> None:
    audit.record(
        db,
        team_id=row.team_id,
        action=action,
        target_type="code_connection",
        target_id=row.id,
        actor_user_id=user.id,
        request=audit.request_info(request),
        # not whose account: this log is never cleared
        details={"host": "GitLab", "writes": row.writes},
    )


# ───────────────────────── using it ─────────────────────────
class _Token:
    """The key of the moment. GitLab's live for two hours, so a long job may need the next one."""

    def __init__(self, row: CodeConnection) -> None:
        self._id, self._until = row.id, row.expires_at
        self._value = box.open_box(row.id, row.box or "")["access"]

    def __call__(self) -> str:
        if self._until - _now() < RENEW_BEFORE:
            self._value, self._until = _renew(self._id)
        return self._value


def _renew(connection_id: uuid.UUID) -> tuple[str, datetime]:
    """In a transaction of its own: GitLab forgets the old token at once, so the new one has to
    stay, whatever the caller does next. The lock keeps two processes from asking at a time."""
    with own_session() as db:
        row = db.scalar(
            select(CodeConnection)
            .where(CodeConnection.id == connection_id, _alive())
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if row is None:
            raise HostUnauthorized(ENDED)
        kept = box.open_box(row.id, row.box or "")
        if row.expires_at - _now() < RENEW_BEFORE:  # nobody did it while we waited
            try:
                got = exchange(grant_type="refresh_token", refresh_token=kept["refresh"])
            except HostUnauthorized:
                _close(row, "GitLab no longer accepts it")
                db.commit()
                raise HostUnauthorized(ENDED) from None
            _keep(row, got)
            kept = {"access": str(got["access_token"])}
        until = row.expires_at
        db.commit()
        return kept["access"], until


def mine(db: Session, team_id: uuid.UUID, user: User) -> CodeConnection | None:
    return db.scalar(
        select(CodeConnection).where(
            CodeConnection.team_id == team_id,
            CodeConnection.user_id == user.id,
            CodeConnection.host == HOST,
            _alive(),
        )
    )


def client_of(row: CodeConnection | None) -> GitLabClient:
    """Without a connection: as everybody sees GitLab."""
    if row is None:
        return client_with(None)
    if row.ended_at is not None:
        raise HostUnauthorized(ENDED)
    return client_with(_Token(row), writes=row.writes)


def client_by_id(db: Session, connection_id: uuid.UUID | None) -> GitLabClient:
    return client_of(db.get_one(CodeConnection, connection_id) if connection_id else None)


def projects(db: Session, team_id: uuid.UUID, user: User, search: str) -> list[RemoteProject]:
    """Only of this person's own account: what a colleague can read is theirs to connect."""
    require(db, user, team_id, "connections")
    row = mine(db, team_id, user)
    if row is None:
        raise NotFound("Connect GitLab first.")
    return [
        RemoteProject(path=f"{p.owner}/{p.name}", url=p.html_url, private=p.private)
        for p in client_of(row).my_projects(search.strip()[:100])
    ]


# ───────────────────────── hearing of pushes ─────────────────────────
def _read_with(db: Session, row: CodeConnection) -> list[Repository]:
    return list(db.scalars(select(Repository).where(Repository.connection_id == row.id)))


def listen(client: GitLabClient, repository: Repository) -> None:
    """GitLab tells us about pushes, where the person let CloudPilot write and may set that up.
    Each repository has a secret of its own; without all this CloudPilot looks every few minutes."""
    if repository.hook_id is not None:
        return
    secret = secrets.token_urlsafe(32)
    address = f"{settings.api_url.rstrip('/')}/webhooks/gitlab"
    repository.hook_id = client.add_hook(
        repository.owner, repository.name, address=address, secret=secret
    )
    repository.hook_secret_hash = digest(secret) if repository.hook_id else None


def _stop_listening(db: Session, row: CodeConnection) -> None:
    client = client_of(row)
    for repository in _read_with(db, row):
        if repository.hook_id is not None:
            client.remove_hook(repository.owner, repository.name, repository.hook_id)
            repository.hook_id = repository.hook_secret_hash = None


# ───────────────────────── what is connected ─────────────────────────
def read(db: Session, team_id: uuid.UUID, user: User) -> CodeAccess:
    manages = "members" in require(db, user, team_id).permissions
    used = (
        select(Repository.connection_id, func.count().label("n"))
        .group_by(Repository.connection_id)
        .subquery()
    )
    rows = db.execute(
        select(CodeConnection, User.name, func.coalesce(used.c.n, 0))
        .join(User, User.id == CodeConnection.user_id)
        .outerjoin(used, used.c.connection_id == CodeConnection.id)
        .where(CodeConnection.team_id == team_id, _alive())
        .order_by(CodeConnection.created_at)
    ).all()
    found = [
        ConnectionRead(
            id=row.id,
            account_name=row.account_name,
            user_id=row.user_id,
            user_name=name,
            writes=row.writes,
            repositories=count,
            created_at=row.created_at,
        )
        for row, name, count in rows
    ]
    return CodeAccess(
        available=is_ready(),
        url=settings.gitlab_url,
        mine=next((one for one in found if one.user_id == user.id), None),
        others=[one for one in found if one.user_id != user.id] if manages else [],
    )


# ───────────────────────── ending ─────────────────────────
def disconnect(
    db: Session,
    team_id: uuid.UUID,
    connection_id: uuid.UUID,
    user: User,
    request: Request | None = None,
) -> None:
    """One's own, or as somebody who manages the team."""
    permissions = require(db, user, team_id).permissions
    row = db.get(CodeConnection, connection_id)
    if row is None or row.team_id != team_id or row.ended_at is not None:
        raise NotFound("Not found.")
    if row.user_id != user.id and "members" not in permissions:
        raise Forbidden("Only the person who connected it, or an admin, can end it.")
    _forget_at_gitlab(db, row)
    _close(row, "Disconnected")
    _note(db, row, user, request, "CODE_DISCONNECTED")
    db.commit()


def _close(row: CodeConnection, why: str) -> None:
    """The row stays, because repositories name it. Who it was at GitLab does not."""
    row.ended_at, row.ended_reason, row.box = _now(), why, None
    row.account_id = row.account_name = ""


def _forget_at_gitlab(db: Session, row: CodeConnection) -> None:
    """Take our addresses off the projects and give the tokens back. It ends here in any case."""
    try:
        _stop_listening(db, row)
        kept = box.open_box(row.id, row.box or "")
        with httpx.Client(timeout=10, transport=transport) as http:
            http.post(
                f"{settings.gitlab_url.rstrip('/')}/oauth/revoke",
                data={
                    "client_id": settings.gitlab_client_id,
                    "client_secret": settings.gitlab_client_secret,
                    "token": kept["refresh"],
                },
            )
    except (CloudPilotError, httpx.HTTPError, ValueError) as exc:
        logger.info("GitLab did not hear of the end: %s", type(exc).__name__)


def end_all(
    db: Session, *, team_id: uuid.UUID | None = None, user_id: uuid.UUID | None = None
) -> None:
    """When somebody leaves a team, or it or the account closes. The caller commits."""
    query = select(CodeConnection).where(_alive())
    if team_id is not None:
        query = query.where(CodeConnection.team_id == team_id)
    if user_id is not None:
        query = query.where(CodeConnection.user_id == user_id)
    for row in db.scalars(query.with_for_update()):
        _close(row, "The person or the team left")
