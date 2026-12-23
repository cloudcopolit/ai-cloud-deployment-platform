from uuid import UUID

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.permissions import Access, access_to, require
from app.db.tenancy import beyond_own_teams
from app.models import Project, Team, TeamMember, User
from app.modules.billing.catalog import begin_free
from app.modules.teams.limits import plan_of
from app.modules.teams.schemas import TeamCreate, TeamRead, TeamUpdate


def _read(db: Session, team: Team, access: Access) -> TeamRead:
    members = db.scalar(
        select(func.count()).select_from(TeamMember).where(TeamMember.team_id == team.id)
    )
    projects = db.scalar(
        select(func.count())
        .select_from(Project)
        .where(Project.team_id == team.id, Project.status == "ACTIVE")
    )
    plan = plan_of(db, team.id)
    return TeamRead(
        id=team.id,
        name=team.name,
        role=access.role,
        permissions=sorted(access.permissions),
        created_at=team.created_at,
        member_count=members or 0,
        project_count=projects or 0,
        plan_code=plan.code if plan else "FREE",
        assistant=team.assistant,
        apps=team.apps,
        paused_reason=access.paused,
        unpaid=team.unpaid_since is not None and team.paused_at is None,
    )


def list_user_teams(db: Session, user: User) -> list[TeamRead]:
    query = (
        select(Team)
        .join(TeamMember, TeamMember.team_id == Team.id)
        .where(TeamMember.user_id == user.id)
        .order_by(TeamMember.joined_at, Team.id)
    )
    if user.token is not None:
        query = query.where(Team.id == user.token.team_id)
    return [_read(db, team, access_to(db, user, team.id)) for team in db.scalars(query)]


def get_team_details(db: Session, team_id: UUID, user: User) -> TeamRead:
    access = require(db, user, team_id)
    return _read(db, db.get_one(Team, team_id), access)


def create_team(db: Session, user: User, data: TeamCreate) -> TeamRead:
    with beyond_own_teams(db, "a team has nobody in it before its first member"):
        team = Team(name=data.name)
        db.add(team)
        db.flush()
        db.add(TeamMember(team_id=team.id, user_id=user.id, role="OWNER"))
        db.flush()
    begin_free(db, team.id)
    db.commit()
    db.refresh(team)
    return _read(db, team, access_to(db, user, team.id))


def update_team(
    db: Session, team_id: UUID, user: User, data: TeamUpdate, request: Request | None = None
) -> TeamRead:
    access = require(db, user, team_id, "members")
    team = db.get_one(Team, team_id)
    if data.name is not None:
        team.name = data.name
    for switch, name in (("assistant", "ASSISTANT"), ("apps", "APPS")):
        on = getattr(data, switch)
        if on is None or on == getattr(team, switch):
            continue
        setattr(team, switch, on)
        audit.record(
            db,
            team_id=team.id,
            action=f"{name}_TURNED_{'ON' if on else 'OFF'}",
            target_type="team",
            target_id=team.id,
            actor_user_id=user.id,
            request=audit.request_info(request),
        )
    db.commit()
    db.refresh(team)
    return _read(db, team, access)
