"""What each part of CloudPilot did in the last 30 days in the projects somebody may see, counted
from what it left behind. Nothing here is an estimate, and a part without work says zero."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, String, and_, cast, false, func, select
from sqlalchemy.orm import Session

from app.core.permissions import theirs
from app.models import (
    AgentRun,
    Alert,
    Architecture,
    ArchitectureVersion,
    AssistantQuestion,
    AuditLog,
    Deployment,
    DeploymentStep,
    Environment,
    Project,
    Repository,
    RepositoryAnalysis,
    User,
)
from app.models.team_member import TeamMember
from app.modules.overview.schemas import CrewKey, CrewMember

WINDOW = timedelta(days=30)


def read(db: Session, user: User) -> list[CrewMember]:
    since = datetime.now(UTC) - WINDOW
    projects = db.scalars(
        select(Project.id)
        .join(TeamMember, TeamMember.team_id == Project.team_id)
        .where(TeamMember.user_id == user.id, theirs(), Project.status == "ACTIVE")
    ).all()

    def counted(
        key: CrewKey,
        at: Any,
        *where: ColumnElement[bool],
        count: ColumnElement[int] | None = None,
        busy: ColumnElement[bool] | None = None,
    ) -> CrewMember:
        done, last, working = db.execute(
            select(
                func.count() if count is None else func.coalesce(func.sum(count), 0),
                func.max(at),
                func.coalesce(func.bool_or(false() if busy is None else busy), False),
            ).where(at > since, *where)
        ).one()
        return CrewMember(key=key, done=done, last_at=last, working=working)

    analyses = and_(
        RepositoryAnalysis.repository_id == Repository.id, Repository.project_id.in_(projects)
    )
    dockerfiles = func.jsonb_array_length(
        func.coalesce(RepositoryAnalysis.analysis_data["dockerfiles"], func.jsonb_build_array())
    )
    designs = and_(
        ArchitectureVersion.architecture_id == Architecture.id,
        Architecture.project_id.in_(projects),
    )
    return [
        counted(
            "ORCHESTRATOR",
            AgentRun.created_at,
            AgentRun.project_id.in_(projects),
            AgentRun.agent_type == "ORCHESTRATOR",
            busy=AgentRun.status == "RUNNING",
        ),
        counted(
            "ANALYSIS",
            RepositoryAnalysis.created_at,
            analyses,
            busy=RepositoryAnalysis.status == "RUNNING",
        ),
        counted(
            "DOCKERFILE",
            RepositoryAnalysis.created_at,
            analyses,
            dockerfiles > 0,
            count=dockerfiles,
        ),
        counted(
            "REPAIR",
            AuditLog.created_at,
            AuditLog.action == "PULL_REQUEST_OPENED",
            AuditLog.target_id == cast(Repository.id, String),
            Repository.project_id.in_(projects),
        ),
        counted("ARCHITECTURE", ArchitectureVersion.created_at, designs),
        # every plan on AWS is code (modules/terraform), and every plan is checked
        *_steps(counted, projects),
        counted(
            "DELIVERY",
            Deployment.created_at,
            Deployment.project_id.in_(projects),
            Deployment.trigger_type == "AUTO",
        ),
        counted(
            "WATCH",
            Alert.opened_at,
            Alert.environment_id == Environment.id,
            Environment.project_id.in_(projects),
        ),
        # a question is nobody's business but of the one who asked
        counted(
            "ASSISTANT",
            AssistantQuestion.created_at,
            AssistantQuestion.user_id == user.id,
            busy=AssistantQuestion.status.in_(("THINKING", "LOOKING")),
        ),
    ]


def _steps(counted: Any, projects: Sequence[UUID]) -> list[CrewMember]:
    """Those whose work is a step of a deployment."""
    on_aws, on_server = Deployment.server_id.is_(None), Deployment.server_id.is_not(None)
    work: tuple[tuple[CrewKey, str, tuple[ColumnElement[bool], ...]], ...] = (
        ("TERRAFORM", "PLAN", (on_aws,)),
        ("REVIEW", "PLAN", ()),
        ("BUILD", "BUILD", ()),
        ("DEPLOYMENT", "APPLY", (on_aws,)),
        ("SERVER", "APPLY", (on_server,)),
    )
    return [
        counted(
            key,
            DeploymentStep.started_at,
            DeploymentStep.deployment_id == Deployment.id,
            Deployment.project_id.in_(projects),
            DeploymentStep.step_type == step,
            DeploymentStep.status.in_(("RUNNING", "SUCCESS", "FAILED")),
            *where,
            busy=DeploymentStep.status == "RUNNING",
        )
        for key, step, where in work
    ]
