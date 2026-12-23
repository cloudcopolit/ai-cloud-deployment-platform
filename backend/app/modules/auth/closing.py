"""Closing an account: the person disappears, what they did stays as the act of "a closed account".
The log of a team is a chain that proves who approved what, so its entries are never removed; they
hold an id, and nothing leads from that id to a person any more."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import Request
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.alerts import tell
from app.core import audit
from app.core.errors import Conflict
from app.deploy.live import live_deployments
from app.models import (
    ApiToken,
    AWSAccount,
    Deployment,
    Project,
    RoleOverride,
    Server,
    Team,
    TeamInvitation,
    TeamMember,
    User,
)
from app.models.deployment import IN_PROGRESS
from app.modules.assistant import service as assistant
from app.modules.auth import sessions

NOBODY_LEFT = "Everybody has left this team."


def close_account(db: Session, user: User, request: Request | None = None) -> None:
    db.refresh(user, with_for_update=True)
    memberships = db.execute(
        select(TeamMember, Team)
        .join(Team, Team.id == TeamMember.team_id)
        .where(TeamMember.user_id == user.id)
        .order_by(Team.name)
        .with_for_update()
    ).all()
    alone = {team.id for member, team in memberships if _others(db, member) == 0}
    if reasons := [
        reason
        for member, team in memberships
        if (reason := _keeps(db, member, team, alone=team.id in alone))
    ]:
        raise Conflict(" ".join(reasons))

    now = datetime.now(UTC)
    for member, team in memberships:
        audit.record(
            db,
            team_id=team.id,
            action="ACCOUNT_CLOSED",
            target_type="user",
            target_id=user.id,
            actor_user_id=user.id,
            request=audit.request_info(request),
        )
        db.delete(member)
        if team.id in alone:
            _close_team(db, team, now)
    db.execute(
        update(ApiToken)
        .where(ApiToken.user_id == user.id, ApiToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    sessions.end_all(db, user)
    tell.stop_telling(db, user_id=user.id)
    assistant.forget(db, user)
    db.execute(delete(RoleOverride).where(RoleOverride.user_id == user.id))
    user.github_user_id = f"closed:{user.id.hex}"  # signing in again makes a new account
    user.name = user.email = user.avatar_url = user.github_login = None
    user.closed_at = now
    db.commit()


def _others(db: Session, member: TeamMember, role: str | None = None) -> int:
    query = select(func.count()).where(
        TeamMember.team_id == member.team_id, TeamMember.user_id != member.user_id
    )
    return db.scalar(query.where(TeamMember.role == role) if role else query) or 0


def _keeps(db: Session, member: TeamMember, team: Team, *, alone: bool) -> str | None:
    """Why this person cannot leave the team yet."""
    if not alone:
        if member.role == "OWNER" and _others(db, member, "OWNER") == 0:
            return f"Make somebody else an owner of {team.name} first."
        return None
    projects = select(Project.id).where(Project.team_id == team.id)
    live = live_deployments()
    running = db.scalar(select(func.count()).where(live.c.project_id.in_(projects))) or 0
    moving = (
        db.scalar(
            select(func.count()).where(
                Deployment.project_id.in_(projects), Deployment.status.in_(IN_PROGRESS)
            )
        )
        or 0
    )
    if running or moving:
        return (
            f"{team.name} still has applications that run or are being deployed. "
            "Destroy them first: nobody else could do it for you."
        )
    return None


def _close_team(db: Session, team: Team, now: datetime) -> None:
    """Nobody is left who could work with it, so nothing of it may work either."""
    team.paused_at, team.paused_reason = now, NOBODY_LEFT
    tell.stop_telling(db, team_id=team.id)
    db.execute(update(Project).where(Project.team_id == team.id).values(status="ARCHIVED"))
    db.execute(
        update(AWSAccount).where(AWSAccount.team_id == team.id).values(status="DISCONNECTED")
    )
    db.execute(
        update(Server)
        .where(Server.team_id == team.id, Server.status != "REVOKED")
        .values(status="REVOKED", revoked_at=now, join_token_hash=None, join_expires_at=None)
    )
    db.execute(
        update(TeamInvitation)
        .where(TeamInvitation.team_id == team.id, TeamInvitation.accepted_at.is_(None))
        .values(revoked_at=now)
    )
