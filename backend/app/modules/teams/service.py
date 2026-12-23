from uuid import UUID

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.permissions import Access, access_to, require
from app.db.tenancy import beyond_own_teams
from app.models import Client, Project, Team, TeamMember, User
from app.modules.billing.catalog import begin_free
from app.modules.teams.limits import plan_of
from app.modules.teams.schemas import ClientName, TeamCreate, TeamRead, TeamUpdate


def _read(db: Session, team: Team, user: User, access: Access) -> TeamRead:
    member = db.get_one(TeamMember, (team.id, user.id))
    client = db.get_one(Client, member.client_id) if member.client_id else None
    members = select(func.count()).select_from(TeamMember).where(TeamMember.team_id == team.id)
    projects = (
        select(func.count())
        .select_from(Project)
        .where(Project.team_id == team.id, Project.status == "ACTIVE")
    )
    if client is not None:
        members = members.where(TeamMember.client_id == client.id)
        projects = projects.where(Project.client_id == client.id)
    plan = plan_of(db, team.id)
    return TeamRead(
        id=team.id,
        name=team.name,
        role=access.role,
        client=ClientName.model_validate(client) if client else None,
        permissions=sorted(access.permissions),
        created_at=team.created_at,
        member_count=db.scalar(members) or 0,
        project_count=db.scalar(projects) or 0,
        plan_code=plan.code if plan else "FREE",
        assistant=team.assistant,
        apps=team.apps,
        paused_reason=access.paused,
        unpaid=client is None and team.unpaid_since is not None and team.paused_at is None,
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
    return [_read(db, team, user, access_to(db, user, team.id)) for team in db.scalars(query)]


def get_team_details(db: Session, team_id: UUID, user: User) -> TeamRead:
    access = require(db, user, team_id)
    return _read(db, db.get_one(Team, team_id), user, access)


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
    return _read(db, team, user, access_to(db, user, team.id))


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
    return _read(db, team, user, access)
