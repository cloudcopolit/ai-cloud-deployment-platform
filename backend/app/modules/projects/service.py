from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.core.errors import NotFound, QuotaExceeded
from app.core.permissions import check_team_role
from app.models import Deployment, Plan, Project, Repository, Subscription, Team, TeamMember, User
from app.modules.projects.schemas import ProjectCreate, ProjectRead, ProjectUpdate


def _rows_per_project(
    db: Session, project_column: InstrumentedAttribute[UUID], project_ids: Sequence[UUID]
) -> dict[UUID, int]:
    """Count rows grouped by project in one query."""
    rows = db.execute(
        select(project_column, func.count())
        .where(project_column.in_(project_ids))
        .group_by(project_column)
    )
    return {project_id: count for project_id, count in rows.tuples()}  # noqa: C416 -- typed rows


def _to_project_reads(db: Session, projects: Sequence[Project]) -> list[ProjectRead]:
    """Read models for many projects with a fixed number of queries, however long the list is."""
    if not projects:
        return []
    project_ids = [p.id for p in projects]
    repo_counts = _rows_per_project(db, Repository.project_id, project_ids)
    deployment_counts = _rows_per_project(db, Deployment.project_id, project_ids)
    teams = db.scalars(select(Team).where(Team.id.in_({p.team_id for p in projects})))
    team_names = {team.id: team.name for team in teams}
    return [
        ProjectRead(
            id=p.id,
            team_id=p.team_id,
            team_name=team_names.get(p.team_id),
            name=p.name,
            description=p.description,
            status=p.status,
            created_at=p.created_at,
            updated_at=p.updated_at,
            repository_count=repo_counts.get(p.id, 0),
            deployment_count=deployment_counts.get(p.id, 0),
        )
        for p in projects
    ]


def _to_project_read(db: Session, project: Project) -> ProjectRead:
    return _to_project_reads(db, [project])[0]


def list_team_projects(
    db: Session, team_id: UUID, user: User, status_filter: str | None = "ACTIVE"
) -> list[ProjectRead]:
    check_team_role(db, user, team_id, "MEMBER")

    query = select(Project).where(Project.team_id == team_id)
    if status_filter:
        query = query.where(Project.status == status_filter)
    query = query.order_by(Project.created_at.desc())

    projects = db.scalars(query).all()
    return _to_project_reads(db, projects)


def list_user_projects(
    db: Session, user: User, status_filter: str | None = "ACTIVE"
) -> list[ProjectRead]:
    user_team_ids = select(TeamMember.team_id).where(TeamMember.user_id == user.id)

    query = select(Project).where(Project.team_id.in_(user_team_ids))
    if status_filter:
        query = query.where(Project.status == status_filter)
    query = query.order_by(Project.created_at.desc())

    projects = db.scalars(query).all()
    return _to_project_reads(db, projects)


def get_project_details(db: Session, project_id: UUID, user: User) -> ProjectRead:
    project = db.get(Project, project_id)
    if not project:
        raise NotFound("Project not found.")

    check_team_role(db, user, project.team_id, "MEMBER")
    return _to_project_read(db, project)


def create_project(db: Session, team_id: UUID, user: User, data: ProjectCreate) -> ProjectRead:
    check_team_role(db, user, team_id, "ADMIN")

    # Check subscription plan limits for max_projects
    sub = db.scalar(
        select(Subscription).where(
            Subscription.team_id == team_id,
            Subscription.status.in_(["ACTIVE", "TRIALING"]),
        )
    )
    if sub:
        plan = db.get(Plan, sub.plan_id)
        if plan and plan.limits and "max_projects" in plan.limits:
            max_projects = plan.limits["max_projects"]
            current_active = (
                db.scalar(
                    select(func.count())
                    .select_from(Project)
                    .where(Project.team_id == team_id, Project.status == "ACTIVE")
                )
                or 0
            )
            if current_active >= max_projects:
                plan_name = plan.name if plan else "current"
                raise QuotaExceeded(
                    f"Plan limit: max {max_projects} active project(s) on {plan_name} plan.",
                    details={"limit": max_projects, "current": current_active},
                )

    project = Project(
        team_id=team_id,
        name=data.name,
        description=data.description,
        status="ACTIVE",
    )
    db.add(project)
    db.commit()
    db.refresh(project)

    return _to_project_read(db, project)


def update_project(db: Session, project_id: UUID, user: User, data: ProjectUpdate) -> ProjectRead:
    project = db.get(Project, project_id)
    if not project:
        raise NotFound("Project not found.")

    check_team_role(db, user, project.team_id, "ADMIN")

    if data.name is not None:
        project.name = data.name
    if data.description is not None:
        project.description = data.description

    db.commit()
    db.refresh(project)
    return _to_project_read(db, project)


def archive_project(db: Session, project_id: UUID, user: User) -> ProjectRead:
    project = db.get(Project, project_id)
    if not project:
        raise NotFound("Project not found.")

    check_team_role(db, user, project.team_id, "ADMIN")

    project.status = "ARCHIVED"
    db.commit()
    db.refresh(project)
    return _to_project_read(db, project)
