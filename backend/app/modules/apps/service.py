"""Letting an app of somebody else act for a person in one team (ADR-078), by OAuth 2.1 as the
Model Context Protocol asks for it: a page of consent, a code for one use, a key for an hour and
another one to get the next hour with. What a person let in ends when they, or an admin, say so."""

from __future__ import annotations

import base64
import hashlib
import re
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode, urlsplit
from uuid import UUID

from fastapi import Request
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.core import audit
from app.core.config import settings
from app.core.errors import BadRequest, CloudPilotError, Forbidden, NotFound
from app.core.one_time_secrets import API_TOKEN, APP_CODE, APP_REFRESH, digest, new_secret
from app.core.permissions import access_to, require
from app.models import ApiToken, ConnectedApp, Team, TeamMember, User
from app.modules.apps import clients
from app.modules.apps.schemas import (
    Allow,
    Allowed,
    AppRead,
    AppScope,
    AppsRead,
    AppTeam,
    Keys,
    Wish,
    WishRead,
)

MOST_PER_PERSON = 20
CODE_LIVES, KEY_LIVES = timedelta(minutes=1), timedelta(hours=1)
UNUSED, LONGEST = timedelta(days=30), timedelta(days=365)
# an app whose connection broke asks again with the old key; nobody else has it so soon
ASKS_AGAIN = timedelta(seconds=60)
SCOPES: tuple[AppScope, ...] = ("read", "propose")
_CHALLENGE = re.compile(r"[A-Za-z0-9_-]{43}")
_VERIFIER = re.compile(r"[A-Za-z0-9._~-]{43,128}")


class OAuthProblem(CloudPilotError):
    """Said the way programs expect it (RFC 6749, 5.2)."""

    status_code = 400

    def __init__(self, error: str, message: str) -> None:
        super().__init__(message)
        self.error = error


def mcp_address() -> str:
    return f"{settings.api_url.rstrip('/')}/mcp"


def issuer() -> str:
    return settings.api_url.rstrip("/")


# ───────────────────────── the page of consent ─────────────────────────
def _back(wish: Wish, **said: str) -> str:
    """The app's address with our answer in it. ``iss`` names us, so that an app that talks to
    several services cannot be made to confuse them (RFC 9207)."""
    answer = {**said, "iss": issuer()}
    if wish.state:
        answer["state"] = wish.state
    joint = "&" if urlsplit(wish.redirect_uri).query else "?"
    return f"{wish.redirect_uri}{joint}{urlencode(answer)}"


def _checked(wish: Wish) -> clients.Client:
    client = clients.find(wish.client_id)
    clients.place_of(client, wish.redirect_uri)
    if wish.response_type != "code":
        raise BadRequest("The app asked in a way CloudPilot does not support.")
    if wish.code_challenge_method != "S256" or not _CHALLENGE.fullmatch(wish.code_challenge):
        raise BadRequest("The app asked without PKCE, which CloudPilot requires.")
    if wish.resource and wish.resource.rstrip("/") not in (mcp_address(), issuer()):
        raise BadRequest("The app asked for a key for another service.")
    return client


def _teams(db: Session, user: User) -> list[AppTeam]:
    rows = db.scalars(
        select(Team)
        .join(TeamMember, TeamMember.team_id == Team.id)
        .where(TeamMember.user_id == user.id, Team.closed_at.is_(None))
        .order_by(Team.name)
    ).all()
    return [
        AppTeam(
            id=team.id,
            name=team.name,
            apps=team.apps,
            may_allow="members" in access_to(db, user, team.id).permissions,
        )
        for team in rows
    ]


def read_wish(db: Session, user: User, wish: Wish) -> WishRead:
    client = _checked(wish)
    asked = set(wish.scope.split())
    return WishRead(
        name=client.name,
        host=client.host,
        goes_to=clients.goes_to(wish.redirect_uri),
        scopes=[scope for scope in SCOPES if scope == "read" or scope in asked],
        teams=_teams(db, user),
        refused=_back(wish, error="access_denied"),
    )


def allow(db: Session, user: User, data: Allow, request: Request | None = None) -> Allowed:
    client = _checked(data.wish)
    access = require(db, user, data.team_id)
    team = db.get_one(Team, data.team_id)
    if not team.apps:
        if "members" not in access.permissions:
            raise Forbidden("An admin of this team has to allow apps first.")
        team.apps = True
        _record(db, team.id, user, "APPS_TURNED_ON", "team", team.id, request)
    now = datetime.now(UTC)
    mine = db.scalars(
        select(ConnectedApp.id).where(
            ConnectedApp.user_id == user.id,
            ConnectedApp.revoked_at.is_(None),
            ConnectedApp.expires_at > now,
        )
    ).all()
    if len(mine) >= MOST_PER_PERSON:
        raise BadRequest(f"You connected {len(mine)} apps; remove one you no longer use.")
    code, stored = new_secret(APP_CODE)
    app = ConnectedApp(
        team_id=team.id,
        user_id=user.id,
        client_id=client.id,
        name=client.name,
        host=client.host,
        goes_to=clients.goes_to(data.wish.redirect_uri),
        scopes=sorted({"read", *data.scopes}),
        code_hash=stored,
        code_challenge=data.wish.code_challenge,
        code_until=now + CODE_LIVES,
        redirect_uri=data.wish.redirect_uri,
        # nobody came for the key: then there is nothing to see in the list either
        expires_at=now + CODE_LIVES,
    )
    db.add(app)
    db.flush()
    details = {"name": app.name, "host": app.host, "goes_to": app.goes_to, "scopes": app.scopes}
    _record(db, team.id, user, "APP_CONNECTED", "connected_app", app.id, request, details)
    db.commit()
    return Allowed(address=_back(data.wish, code=code))


def _record(
    db: Session,
    team_id: UUID,
    user: User,
    action: str,
    target_type: str,
    target_id: UUID,
    request: Request | None,
    details: dict[str, Any] | None = None,
) -> None:
    audit.record(
        db,
        team_id=team_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        actor_user_id=user.id,
        request=audit.request_info(request),
        details=details or {},
    )


# ───────────────────────── keys ─────────────────────────
def _next_keys(db: Session, app: ConnectedApp, now: datetime) -> Keys:
    key, stored = new_secret(API_TOKEN)
    refresh, refresh_stored = new_secret(APP_REFRESH)
    db.add(
        ApiToken(
            team_id=app.team_id,
            user_id=app.user_id,
            app_id=app.id,
            name=app.name,
            prefix=key[:10],
            token_hash=stored,
            scopes=list(app.scopes),
            expires_at=now + KEY_LIVES,
        )
    )
    app.refresh_before, app.refresh_hash = app.refresh_hash, refresh_stored
    app.refreshed_at = now
    app.expires_at = min(now + UNUSED, (app.created_at or now) + LONGEST)
    db.commit()
    return Keys(
        access_token=key,
        expires_in=int(KEY_LIVES.total_seconds()),
        refresh_token=refresh,
        scope=" ".join(app.scopes),
    )


def give_keys(db: Session, form: dict[str, str]) -> Keys:
    """The app comes with the code, or for its next hour."""
    kind = form.get("grant_type")
    if kind == "authorization_code":
        return _by_code(db, form)
    if kind == "refresh_token":
        return _by_refresh(db, form)
    raise OAuthProblem("unsupported_grant_type", "Ask with a code or a refresh token.")


def _by_code(db: Session, form: dict[str, str]) -> Keys:
    now = datetime.now(UTC)
    app = db.scalar(
        select(ConnectedApp)
        .where(ConnectedApp.code_hash == digest(form.get("code", "")))
        .with_for_update()
    )
    wrong = OAuthProblem("invalid_grant", "This code is not valid, or was used before.")
    if app is None or app.revoked_at is not None or app.code_challenge is None:
        raise wrong
    if app.refreshed_at is not None:
        # used a second time: somebody has it who should not, so nobody keeps anything
        _end(db, app, now)
        db.commit()
        raise wrong
    verifier = form.get("code_verifier", "")
    made = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode()
    if (
        app.code_until is None
        or app.code_until < now
        or not _VERIFIER.fullmatch(verifier)
        or not secrets.compare_digest(made.rstrip("="), app.code_challenge)
        or form.get("client_id") != app.client_id
        or form.get("redirect_uri", app.redirect_uri) != app.redirect_uri
    ):
        raise wrong
    return _next_keys(db, app, now)


def _by_refresh(db: Session, form: dict[str, str]) -> Keys:
    now = datetime.now(UTC)
    presented = digest(form.get("refresh_token", ""))
    app = db.scalar(
        select(ConnectedApp)
        .where(
            or_(ConnectedApp.refresh_hash == presented, ConnectedApp.refresh_before == presented)
        )
        .with_for_update()
    )
    wrong = OAuthProblem("invalid_grant", "This connection has ended. Connect the app again.")
    if (
        app is None
        or app.revoked_at is not None
        or app.expires_at < now
        or form.get("client_id", app.client_id) != app.client_id
    ):
        raise wrong
    if app.refresh_hash != presented and now - (app.refreshed_at or now) > ASKS_AGAIN:
        # an old one long after it was exchanged: one of the two who have it is a stranger
        _end(db, app, now)
        db.commit()
        raise wrong
    return _next_keys(db, app, now)


def _end(db: Session, app: ConnectedApp, now: datetime) -> None:
    app.revoked_at = now
    db.execute(
        update(ApiToken)
        .where(ApiToken.app_id == app.id, ApiToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )


def give_back(db: Session, key: str) -> None:
    """The app itself says that it is done (RFC 7009). It learns nothing from the answer."""
    app = db.scalar(select(ConnectedApp).where(ConnectedApp.refresh_hash == digest(key)))
    if app is None:
        app = db.scalar(
            select(ConnectedApp)
            .join(ApiToken, ApiToken.app_id == ConnectedApp.id)
            .where(ApiToken.token_hash == digest(key))
        )
    if app is not None and app.revoked_at is None:
        _end(db, app, datetime.now(UTC))
        db.commit()


# ───────────────────────── the list ─────────────────────────
def list_apps(db: Session, team_id: UUID, user: User) -> AppsRead:
    """Your own; those of everybody for people who manage the team."""
    access = require(db, user, team_id)
    query = (
        select(ConnectedApp, User)
        .join(User, User.id == ConnectedApp.user_id)
        .where(
            ConnectedApp.team_id == team_id,
            ConnectedApp.revoked_at.is_(None),
            ConnectedApp.refreshed_at.is_not(None),
            ConnectedApp.expires_at > datetime.now(UTC),
        )
        .order_by(ConnectedApp.created_at.desc())
    )
    if "members" not in access.permissions:
        query = query.where(ConnectedApp.user_id == user.id)
    return AppsRead(
        address=mcp_address(),
        apps=[
            AppRead.model_validate(app).model_copy(update={"user_name": who.name or who.email})
            for app, who in db.execute(query)
        ],
    )


def remove(
    db: Session, team_id: UUID, app_id: UUID, user: User, request: Request | None = None
) -> None:
    access = require(db, user, team_id)
    app = db.get(ConnectedApp, app_id)
    if (
        app is None
        or app.team_id != team_id
        or (app.user_id != user.id and "members" not in access.permissions)
    ):
        raise NotFound("App not found.")
    if app.revoked_at is None:
        _end(db, app, datetime.now(UTC))
        name = {"name": app.name}
        _record(db, team_id, user, "APP_REMOVED", "connected_app", app.id, request, name)
    db.commit()


# ───────────────────────── what programs read first ─────────────────────────
def about_the_resource() -> dict[str, Any]:
    """RFC 9728."""
    return {
        "resource": mcp_address(),
        "authorization_servers": [issuer()],
        "scopes_supported": ["read"],
        "bearer_methods_supported": ["header"],
        "resource_name": "CloudPilot",
        "resource_documentation": f"{settings.frontend_url}/guide/apps",
    }


def about_signing_in() -> dict[str, Any]:
    """RFC 8414."""
    here = issuer()
    return {
        "issuer": here,
        "authorization_endpoint": f"{settings.frontend_url}/connect-app",
        "token_endpoint": f"{here}/oauth/token",
        "registration_endpoint": f"{here}/oauth/register",
        "revocation_endpoint": f"{here}/oauth/revoke",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": ["none"],
        "revocation_endpoint_auth_methods_supported": ["none"],
        "client_id_metadata_document_supported": True,
        "authorization_response_iss_parameter_supported": True,
        "scopes_supported": list(SCOPES),
        "service_documentation": f"{settings.frontend_url}/guide/apps",
    }
