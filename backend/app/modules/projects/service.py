from collections.abc import Sequence
from uuid import UUID

from fastapi import Request
from sqlalchemy import Select, func, select
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.core.errors import Conflict
from app.core.permissions import access_to, get_project_for_user, require, theirs
from app.deploy.live import live_deployments
from app.models import Client, Deployment, Environment, Project, Repository, Team, TeamMember, User
from app.modules.clients.lookup import client_of, give_project
from app.modules.projects.schemas import (
    ProjectCreate,
    ProjectEnvironment,
    ProjectRead,
    ProjectUpdate,
)
from app.modules.teams.limits import check_limit


def _rows_per_project(
    db: Session, project_column: InstrumentedAttribute[UUID], project_ids: Sequence[UUID]
) -> dict[UUID, int]:
    """Count rows grouped by project in one query."""
    rows = db.execute(
        select(project_column, func.count())
        .where(project_column.in_(project_ids))
        .group_by(project_column)
    )
    return {row[0]: row[1] for row in rows}


def _environments(db: Session, project_ids: Sequence[UUID]) -> dict[UUID, list[ProjectEnvironment]]:
    found: dict[UUID, list[ProjectEnvironment]] = {}
    rows = db.scalars(
        select(Environment)
        .where(
            Environment.project_id.in_(project_ids),
            Environment.archived_at.is_(None),
            Environment.preview_of_id.is_(None),  # they stand with the one they copy
        )
        .order_by(Environment.created_at, Environment.name)
    )
    for row in rows:
        found.setdefault(row.project_id, []).append(ProjectEnvironment.model_validate(row))
    return found


def _to_project_reads(db: Session, projects: Sequence[Project]) -> list[ProjectRead]:
    """Read models for many projects with a fixed number of queries, however long the list is."""
    if not projects:
        return []
    project_ids = [p.id for p in projects]
    repo_counts = _rows_per_project(db, Repository.project_id, project_ids)
    deployment_counts = _rows_per_project(db, Deployment.project_id, project_ids)
    teams = db.scalars(select(Team).where(Team.id.in_({p.team_id for p in projects})))
    team_names = {team.id: team.name for team in teams}
    client_ids = {p.client_id for p in projects if p.client_id}
    clients = db.scalars(select(Client).where(Client.id.in_(client_ids))) if client_ids else ()
    client_names = {client.id: client.name for client in clients}
    environments = _environments(db, project_ids)
    return [
        ProjectRead(
            id=p.id,
            team_id=p.team_id,
            team_name=team_names.get(p.team_id),
            client_id=p.client_id,
            client_name=client_names.get(p.client_id) if p.client_id else None,
            name=p.name,
            description=p.description,
            status=p.status,
            created_at=p.created_at,
            updated_at=p.updated_at,
            repository_count=repo_counts.get(p.id, 0),
            deployment_count=deployment_counts.get(p.id, 0),
            environments=environments.get(p.id, []),
        )
        for p in projects
    ]


def _to_project_read(db: Session, project: Project, user: User) -> ProjectRead:
    access = access_to(db, user, project.team_id, project_id=project.id)
    read = _to_project_reads(db, [project])[0]
    return read.model_copy(update={"permissions": sorted(access.permissions)})


def _of_people(user: User) -> Select[Project]:
    """Of their teams, and of their client where they were invited to one."""
    return (
        select(Project)
        .join(TeamMember, TeamMember.team_id == Project.team_id)
        .where(TeamMember.user_id == user.id, theirs())
    )


def list_team_projects(
    db: Session, team_id: UUID, user: User, status_filter: str | None = "ACTIVE"
) -> list[ProjectRead]:
    require(db, user, team_id)
    query = _of_people(user).where(Project.team_id == team_id)
    if status_filter:
        query = query.where(Project.status == status_filter)
    query = query.order_by(Project.created_at.desc())

    projects = db.scalars(query).all()
    return _to_project_reads(db, projects)


def list_user_projects(
    db: Session, user: User, status_filter: str | None = "ACTIVE"
) -> list[ProjectRead]:
    query = _of_people(user)
    if user.token is not None:
        query = query.where(Project.team_id == user.token.team_id)
    if status_filter:
        query = query.where(Project.status == status_filter)
    query = query.order_by(Project.created_at.desc())

    projects = db.scalars(query).all()
    return _to_project_reads(db, projects)


def get_project_details(db: Session, project_id: UUID, user: User) -> ProjectRead:
    project = get_project_for_user(db, user, project_id)
    return _to_project_read(db, project, user)


def create_project(db: Session, team_id: UUID, user: User, data: ProjectCreate) -> ProjectRead:
    require(db, user, team_id, "environments")

    active = db.scalar(
        select(func.count())
        .select_from(Project)
        .where(Project.team_id == team_id, Project.status == "ACTIVE")
    )
    check_limit(db, team_id, "max_projects", active or 0, "active project")

    client = client_of(db, team_id, data.client_id) if data.client_id else None
    project = Project(
        team_id=team_id,
        client_id=client.id if client else None,
        name=data.name,
        description=data.description,
        status="ACTIVE",
    )
    db.add(project)
    db.commit()
    db.refresh(project)

    return _to_project_read(db, project, user)


def update_project(
    db: Session, project_id: UUID, user: User, data: ProjectUpdate, request: Request | None = None
) -> ProjectRead:
    project = get_project_for_user(db, user, project_id, "environments")

    if data.name is not None:
        project.name = data.name
    if data.description is not None:
        project.description = data.description
    if "client_id" in data.model_fields_set and data.client_id != project.client_id:
        give_project(db, project, data.client_id, user, request)

    db.commit()
    db.refresh(project)
    return _to_project_read(db, project, user)


def archive_project(db: Session, project_id: UUID, user: User) -> ProjectRead:
    project = get_project_for_user(db, user, project_id, "environments")
    live = live_deployments()
    if db.scalar(select(live.c.id).where(live.c.project_id == project.id).limit(1)) is not None:
        raise Conflict(
            "Something of this project still runs. Destroy its environments first, or detach what "
            "should go on without CloudPilot."
        )
    project.status = "ARCHIVED"
    db.commit()
    db.refresh(project)
    return _to_project_read(db, project, user)
