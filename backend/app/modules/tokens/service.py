"""API tokens (ADR-053): for the command line and for pipelines. A token acts for the person who
made it, in one team, and never with more rights than its scopes or the person have."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import Request
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core import audit
from app.core.errors import BadRequest, NotFound
from app.core.one_time_secrets import API_TOKEN, digest, new_secret
from app.core.permissions import Permission, require
from app.models import ApiToken, ConnectedApp, User
from app.models.user import TokenAccess
from app.modules.tokens.schemas import TokenCreate, TokenCreated, TokenRead

MOST_PER_PERSON = 20
NOTE_USE_EVERY = timedelta(minutes=5)
SCOPES: dict[str, frozenset[Permission]] = {
    "read": frozenset({"view", "team", "details"}),
    "deploy": frozenset({"develop", "deploy"}),
    "variables": frozenset({"variables"}),
    "approve": frozenset({"approve"}),
    # only of connected apps: change settings and ask for a plan. No scope of theirs approves one
    "propose": frozenset({"deploy", "environments"}),
}


# keys of pipelines and of apps live for an hour, and stand on pages of their own
_OF_PEOPLE = (ApiToken.environment_id.is_(None), ApiToken.app_id.is_(None))


def _alive():
    return select(ApiToken).where(
        ApiToken.revoked_at.is_(None), ApiToken.expires_at > datetime.now(UTC)
    )


def sign_in(db: Session, key: str) -> User | None:
    """The person a token stands for, limited to what the token may do."""
    row = db.scalar(_alive().where(ApiToken.token_hash == digest(key)))
    user = db.get(User, row.user_id) if row else None
    if row is None or user is None:
        return None
    permissions = frozenset[str]().union(*(SCOPES.get(scope, frozenset()) for scope in row.scopes))
    user.token = TokenAccess(
        row.id, row.team_id, permissions, row.name, row.environment_id, app=row.app_id is not None
    )
    now = datetime.now(UTC)
    if row.last_used_at is None or now - row.last_used_at > NOTE_USE_EVERY:
        row.last_used_at = now
        db.commit()
    return user


def _read(row: ApiToken, owner: User) -> TokenRead:
    name = owner.name or owner.email
    return TokenRead.model_validate(row).model_copy(update={"user_name": name})


def list_tokens(db: Session, team_id: UUID, user: User) -> list[TokenRead]:
    """Your own tokens; those of everybody for people who manage the team."""
    access = require(db, user, team_id)
    query = (
        _alive()
        .add_columns(User)
        .join(User, User.id == ApiToken.user_id)
        .where(ApiToken.team_id == team_id, *_OF_PEOPLE)
        .order_by(ApiToken.created_at.desc())
    )
    if "members" not in access.permissions:
        query = query.where(ApiToken.user_id == user.id)
    return [_read(row, owner) for row, owner in db.execute(query)]


def create_token(
    db: Session, team_id: UUID, user: User, data: TokenCreate, request: Request | None = None
) -> TokenCreated:
    require(db, user, team_id)
    mine = db.scalars(
        _alive().where(
            ApiToken.team_id == team_id,
            ApiToken.user_id == user.id,
            *_OF_PEOPLE,
        )
    ).all()
    if len(mine) >= MOST_PER_PERSON:
        raise BadRequest(f"You have {len(mine)} tokens; remove one you no longer use.")
    key, stored = new_secret(API_TOKEN)
    row = ApiToken(
        team_id=team_id,
        user_id=user.id,
        name=data.name,
        prefix=key[:10],
        token_hash=stored,
        scopes=list(data.scopes),
        expires_at=datetime.now(UTC) + timedelta(days=data.expires_in_days),
    )
    db.add(row)
    db.flush()
    audit.record(
        db,
        team_id=team_id,
        action="API_TOKEN_CREATED",
        target_type="api_token",
        target_id=row.id,
        actor_user_id=user.id,
        request=audit.request_info(request),
        details={"name": data.name, "scopes": row.scopes, "days": data.expires_in_days},
    )
    db.commit()
    db.refresh(row)
    return TokenCreated(**_read(row, user).model_dump(), token=key)


def end_all(db: Session, *, team_id: UUID | None = None, user_id: UUID | None = None) -> None:
    """Everything that acts for a person or in a team without them: tokens and connected apps."""
    now = datetime.now(UTC)
    for model in (ApiToken, ConnectedApp):
        query = update(model).where(model.revoked_at.is_(None))
        if team_id is not None:
            query = query.where(model.team_id == team_id)
        if user_id is not None:
            query = query.where(model.user_id == user_id)
        db.execute(query.values(revoked_at=now))


def revoke_token(
    db: Session, team_id: UUID, token_id: UUID, user: User, request: Request | None = None
) -> None:
    access = require(db, user, team_id)
    row = db.get(ApiToken, token_id)
    if (
        row is None
        or row.team_id != team_id
        or (row.user_id != user.id and "members" not in access.permissions)
    ):
        raise NotFound("Token not found.")
    if row.revoked_at is None:
        row.revoked_at = datetime.now(UTC)
        audit.record(
            db,
            team_id=team_id,
            action="API_TOKEN_REVOKED",
            target_type="api_token",
            target_id=row.id,
            actor_user_id=user.id,
            request=audit.request_info(request),
            details={"name": row.name},
        )
    db.commit()
