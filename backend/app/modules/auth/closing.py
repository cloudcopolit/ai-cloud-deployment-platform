"""Closing an account: the person disappears, what they did stays as the act of "a closed account".
The log of a team is a chain that proves who approved what, so its entries are never removed; they
hold an id, and nothing leads from that id to a person any more."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import Request
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.alerts import tell
from app.core import audit
from app.core.errors import Conflict
from app.db.tenancy import beyond_own_teams
from app.deploy.live import live_deployments
from app.models import (
    Deployment,
    Project,
    RoleOverride,
    Team,
    TeamMember,
    User,
)
from app.models.deployment import IN_PROGRESS
from app.modules.assistant import service as assistant
from app.modules.auth import sessions
from app.modules.code import service as code
from app.modules.teams import closing
from app.modules.tokens import service as tokens


def close_account(db: Session, user: User, request: Request | None = None) -> None:
    with beyond_own_teams(db, "the person leaves every team on the way"):
        _close(db, user, request)


def _close(db: Session, user: User, request: Request | None) -> None:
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
            closing.close_down(db, team, now)
    tokens.end_all(db, user_id=user.id)
    code.end_all(db, user_id=user.id)
    sessions.end_all(db, user)
    tell.stop_telling(db, user_id=user.id)
    assistant.forget(db, user)
    db.execute(delete(RoleOverride).where(RoleOverride.user_id == user.id))
    user.github_user_id = f"closed:{user.id.hex}"  # signing in again makes a new account
    user.name = user.email = user.avatar_url = user.github_login = None
    user.second_factor = None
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
            "Destroy or detach them first: nobody else could do it for you."
        )
    if closing.owes(db, team.id):
        return (
            f"{team.name} has a plan that costs something. Close the team first, on its page: "
            "there may be a last invoice."
        )
    return None
