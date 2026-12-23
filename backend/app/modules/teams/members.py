"""People of a team: their role, exceptions to it, and leaving."""

from uuid import UUID

from fastapi import Request
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.alerts import tell
from app.core import audit
from app.core.errors import BadRequest, Conflict, Forbidden, NotFound
from app.core.permissions import require
from app.models import Environment, Project, RoleOverride, TeamMember, User
from app.models.team_member import CLIENT_ROLES
from app.modules.code import service as code
from app.modules.teams.schemas import (
    ExceptionCreate,
    ExceptionRead,
    MemberUpdate,
    TeamMemberRead,
)
from app.modules.tokens import service as tokens

ONE_CLIENT = (
    "Somebody of one client can be a developer, approver or viewer. The other roles are about the "
    "whole team."
)


def _member(db: Session, team_id: UUID, user_id: UUID) -> TeamMember:
    found = db.get(TeamMember, (team_id, user_id), with_for_update=True)
    if found is None:
        raise NotFound("This person is not in the team.")
    return found


def _keep_an_owner(db: Session, team_id: UUID, leaving: TeamMember) -> None:
    if leaving.role != "OWNER":
        return
    # lock every owner, so two of them cannot leave at the same moment
    owners = db.scalars(
        select(TeamMember)
        .where(TeamMember.team_id == team_id, TeamMember.role == "OWNER")
        .with_for_update()
    ).all()
    if len(owners) <= 1:
        raise Conflict("A team needs an owner. Make somebody else an owner first.")


def _read(member: TeamMember, user: User) -> TeamMemberRead:
    return TeamMemberRead(
        user_id=user.id,
        name=user.name,
        email=user.email,
        avatar_url=user.avatar_url,
        role=member.role,
        client_id=member.client_id,
        joined_at=member.joined_at,
    )


def list_team_members(db: Session, team_id: UUID, user: User) -> list[TeamMemberRead]:
    """Of a team that works for several clients, each client sees its own people only."""
    access = require(db, user, team_id)
    manages = "members" in access.permissions
    own = db.get_one(TeamMember, (team_id, user.id)).client_id
    query = (
        select(TeamMember, User)
        .join(User, User.id == TeamMember.user_id)
        .where(TeamMember.team_id == team_id)
        .order_by(TeamMember.joined_at, User.id)
    )
    if own is not None:
        query = query.where(TeamMember.client_id == own)
    return [
        _read(member, person).model_copy(
            update={"second_factor": person.second_factor if manages else None}
        )
        for member, person in db.execute(query)
    ]


def change_role(
    db: Session,
    team_id: UUID,
    user_id: UUID,
    user: User,
    data: MemberUpdate,
    request: Request | None = None,
) -> TeamMemberRead:
    access = require(db, user, team_id, "members")
    member = _member(db, team_id, user_id)
    if "OWNER" in {member.role, data.role} and "own" not in access.permissions:
        raise Forbidden("Only an owner can make or change an owner.")
    if member.client_id is not None and data.role not in CLIENT_ROLES:
        raise BadRequest(ONE_CLIENT)
    before = member.role
    if before != data.role:
        _keep_an_owner(db, team_id, member)
        member.role = data.role
        audit.record(
            db,
            team_id=team_id,
            action="MEMBER_ROLE_CHANGED",
            target_type="user",
            target_id=user_id,
            actor_user_id=user.id,
            request=audit.request_info(request),
            details={"from": before, "to": data.role},
        )
    db.commit()
    return _read(member, db.get_one(User, user_id))


def remove_member(
    db: Session, team_id: UUID, user_id: UUID, user: User, request: Request | None = None
) -> None:
    """Take somebody out, or leave. Their tokens stop at once; what they did stays in the log."""
    leaving = user_id == user.id
    access = require(db, user, team_id, "view" if leaving else "members")
    member = _member(db, team_id, user_id)
    if member.role == "OWNER" and not leaving and "own" not in access.permissions:
        raise Forbidden("Only an owner can remove an owner.")
    _keep_an_owner(db, team_id, member)
    tokens.end_all(db, team_id=team_id, user_id=user_id)
    code.end_all(db, team_id=team_id, user_id=user_id)
    db.execute(
        delete(RoleOverride).where(RoleOverride.team_id == team_id, RoleOverride.user_id == user_id)
    )
    tell.stop_telling(db, team_id=team_id, user_id=user_id)
    db.delete(member)
    audit.record(
        db,
        team_id=team_id,
        action="MEMBER_LEFT" if leaving else "MEMBER_REMOVED",
        target_type="user",
        target_id=user_id,
        actor_user_id=user.id,
        request=audit.request_info(request),
        details={"role": member.role},
    )
    db.commit()


# ───────────────────────── exceptions ─────────────────────────
def _read_exception(
    row: RoleOverride, person: User, project: Project, environment: Environment | None
) -> ExceptionRead:
    return ExceptionRead(
        id=row.id,
        user_id=person.id,
        user_name=person.name or person.email,
        project_id=project.id,
        project_name=project.name,
        environment_id=environment.id if environment else None,
        environment_name=environment.name if environment else None,
        role=row.role,
        created_at=row.created_at,
    )


def list_exceptions(db: Session, team_id: UUID, user: User) -> list[ExceptionRead]:
    require(db, user, team_id, "members")
    rows = db.execute(
        select(RoleOverride, User, Project, Environment)
        .join(User, User.id == RoleOverride.user_id)
        .join(Project, Project.id == RoleOverride.project_id)
        .outerjoin(Environment, Environment.id == RoleOverride.environment_id)
        .where(RoleOverride.team_id == team_id)
        .order_by(User.name, Project.name, Environment.name)
    )
    return [_read_exception(*row) for row in rows]


def add_exception(
    db: Session,
    team_id: UUID,
    user: User,
    data: ExceptionCreate,
    request: Request | None = None,
) -> ExceptionRead:
    """Another role for one member in one project or environment. A second one for the same place
    replaces the first."""
    require(db, user, team_id, "members")
    member = _member(db, team_id, data.user_id)
    if member.role == "OWNER":
        raise BadRequest("An owner can do everything everywhere; change their role first.")
    project = db.get(Project, data.project_id)
    if project is None or project.team_id != team_id:
        raise NotFound("Project not found.")
    if member.client_id is not None and member.client_id != project.client_id:
        raise BadRequest("This person belongs to one client, and the project does not.")
    environment = db.get(Environment, data.environment_id) if data.environment_id else None
    if data.environment_id and (environment is None or environment.project_id != project.id):
        raise NotFound("Environment not found.")
    db.execute(
        delete(RoleOverride).where(
            RoleOverride.user_id == data.user_id,
            RoleOverride.project_id == project.id,
            RoleOverride.environment_id.is_not_distinct_from(data.environment_id),
        )
    )
    row = RoleOverride(
        team_id=team_id,
        user_id=data.user_id,
        project_id=project.id,
        environment_id=data.environment_id,
        role=data.role,
        created_by=user.id,
    )
    db.add(row)
    audit.record(
        db,
        team_id=team_id,
        action="ROLE_EXCEPTION_ADDED",
        target_type="user",
        target_id=data.user_id,
        actor_user_id=user.id,
        request=audit.request_info(request),
        details={
            "project": project.name,
            "environment": environment.name if environment else None,
            "role": data.role,
        },
    )
    db.commit()
    db.refresh(row)
    return _read_exception(row, db.get_one(User, data.user_id), project, environment)


def remove_exception(
    db: Session, team_id: UUID, exception_id: UUID, user: User, request: Request | None = None
) -> None:
    require(db, user, team_id, "members")
    row = db.get(RoleOverride, exception_id)
    if row is None or row.team_id != team_id:
        raise NotFound("Exception not found.")
    db.delete(row)
    audit.record(
        db,
        team_id=team_id,
        action="ROLE_EXCEPTION_REMOVED",
        target_type="user",
        target_id=row.user_id,
        actor_user_id=user.id,
        request=audit.request_info(request),
        details={"role": row.role},
    )
    db.commit()
