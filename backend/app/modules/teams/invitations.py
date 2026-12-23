"""Inviting somebody: a link for one named person, valid for a week, usable once."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.config import settings
from app.core.errors import Conflict, Forbidden, NotFound
from app.core.one_time_secrets import INVITATION, digest_of, new_secret
from app.core.permissions import require
from app.core.ratelimit import limit_team
from app.db.tenancy import beyond_own_teams
from app.models import Client, Team, TeamInvitation, TeamMember, User
from app.modules.clients.lookup import client_of
from app.modules.teams.schemas import (
    InvitationCreate,
    InvitationCreated,
    InvitationPreview,
    InvitationRead,
    JoinedTeam,
)

VALID_FOR = timedelta(days=7)


def _open(team_id: UUID | None = None):
    query = select(TeamInvitation).where(
        TeamInvitation.accepted_at.is_(None),
        TeamInvitation.revoked_at.is_(None),
        TeamInvitation.expires_at > datetime.now(UTC),
    )
    return query.where(TeamInvitation.team_id == team_id) if team_id else query


def list_invitations(db: Session, team_id: UUID, user: User) -> list[InvitationRead]:
    require(db, user, team_id, "members")
    rows = db.scalars(_open(team_id).order_by(TeamInvitation.created_at.desc())).all()
    return [InvitationRead.model_validate(row) for row in rows]


def invite(
    db: Session,
    team_id: UUID,
    user: User,
    data: InvitationCreate,
    request: Request | None = None,
) -> InvitationCreated:
    """The answer holds the link; it is not kept and cannot be shown again."""
    access = require(db, user, team_id, "members")
    if data.role == "OWNER" and "own" not in access.permissions:
        raise Forbidden("Only an owner can invite an owner.")
    client = client_of(db, team_id, data.client_id) if data.client_id else None
    limit_team(db, team_id, "invitations")
    waiting = db.scalars(_open(team_id)).all()
    if any((w.email, w.github_login) == (data.email, data.github_login) for w in waiting):
        raise Conflict("This person already has an open invitation. Withdraw it first.")
    if data.email and db.scalar(
        select(TeamMember.user_id)
        .join(User, User.id == TeamMember.user_id)
        .where(TeamMember.team_id == team_id, func.lower(User.email) == data.email)
    ):
        raise Conflict("This person is already in the team.")
    key, stored = new_secret(INVITATION)
    row = TeamInvitation(
        team_id=team_id,
        email=data.email,
        github_login=data.github_login,
        role=data.role,
        client_id=client.id if client else None,
        token_hash=stored,
        invited_by=user.id,
        expires_at=datetime.now(UTC) + VALID_FOR,
    )
    db.add(row)
    db.flush()
    audit.record(
        db,
        team_id=team_id,
        action="MEMBER_INVITED",
        target_type="invitation",
        target_id=row.id,
        actor_user_id=user.id,
        request=audit.request_info(request),
        details={
            "person": _person(row),
            "role": data.role,
            **({"client": client.name} if client else {}),
        },
    )
    db.commit()
    db.refresh(row)
    # behind '#': browsers do not send it, so it stays out of every log on the way
    link = f"{settings.frontend_url}/invite#{key}"
    return InvitationCreated(**InvitationRead.model_validate(row).model_dump(), link=link)


def _person(row: TeamInvitation) -> str | None:
    """Enough to recognize them in the log, which keeps its entries for good."""
    if row.email:
        name, _, host = row.email.partition("@")
        return f"{name[:1]}***@{host}"
    return row.github_login


def withdraw(
    db: Session, team_id: UUID, invitation_id: UUID, user: User, request: Request | None = None
) -> None:
    require(db, user, team_id, "members")
    row = db.get(TeamInvitation, invitation_id)
    if row is None or row.team_id != team_id or row.accepted_at is not None:
        raise NotFound("Invitation not found.")
    row.revoked_at = datetime.now(UTC)
    audit.record(
        db,
        team_id=team_id,
        action="INVITATION_WITHDRAWN",
        target_type="invitation",
        target_id=row.id,
        actor_user_id=user.id,
        request=audit.request_info(request),
        details={"person": _person(row)},
    )
    db.commit()


# ───────────────────────── the invited person ─────────────────────────
def _find(db: Session, key: str, *, lock: bool = False) -> TeamInvitation:
    query = _open().where(TeamInvitation.token_hash == digest_of(key, INVITATION))
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise NotFound("This invitation is not valid any more. Ask for a new one.")
    return row


def _is_for(row: TeamInvitation, user: User) -> bool:
    if row.github_login:
        return (user.github_login or "").lower() == row.github_login
    return (user.email or "").lower() == row.email


def preview(db: Session, key: str, user: User) -> InvitationPreview:
    with beyond_own_teams(db, "whoever was invited is not in the team yet"):
        row = _find(db, key)
        return InvitationPreview(
            team_name=db.get_one(Team, row.team_id).name,
            invited_by=db.get_one(User, row.invited_by).name,
            role=row.role,
            client=db.get_one(Client, row.client_id).name if row.client_id else None,
            person=row.email or f"@{row.github_login}",
            is_you=_is_for(row, user),
        )


def accept(db: Session, key: str, user: User, request: Request | None = None) -> JoinedTeam:
    with beyond_own_teams(db, "whoever was invited is not in the team yet"):
        row = _find(db, key, lock=True)
        if not _is_for(row, user):
            whom = row.email or f"@{row.github_login}"
            raise Forbidden(
                f"This invitation is for {whom}. Sign in as that person, or ask for an invitation "
                "of your own."
            )
        if db.get(TeamMember, (row.team_id, user.id)) is None:
            db.add(
                TeamMember(
                    team_id=row.team_id, user_id=user.id, role=row.role, client_id=row.client_id
                )
            )
            audit.record(
                db,
                team_id=row.team_id,
                action="MEMBER_JOINED",
                target_type="user",
                target_id=user.id,
                actor_user_id=user.id,
                request=audit.request_info(request),
                details={"role": row.role, "invitation": str(row.id)},
            )
        row.accepted_at, row.accepted_by = datetime.now(UTC), user.id
        db.commit()
    return JoinedTeam(team_id=row.team_id)
