"""A month after a team ended, what it told us is deleted: reports, designs, plans, settings and
names of variables. What stays are the names that its invoices use, the invoices with the days of
use behind them, and the activity log. The privacy policy promises this
(frontend/src/lib/legal/privacy.ts)."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import Select, delete, null, select, update
from sqlalchemy.orm import Session

from app.models import (
    AgentRun,
    AgentTask,
    Alert,
    Approval,
    Architecture,
    ArchitectureVersion,
    BillingAccount,
    Commit,
    Deployment,
    DeploymentStep,
    Environment,
    EnvironmentDomain,
    EnvironmentServer,
    EnvironmentVariable,
    InfrastructureResource,
    Notification,
    NotificationChannel,
    Project,
    Repository,
    RepositoryAnalysis,
    Server,
    ServerQuestion,
    ServerWork,
    Service,
    SiteCheck,
    SupportConsent,
    SupportVisit,
    Team,
)

logger = logging.getLogger("cloudpilot.worker")
KEPT_FOR = timedelta(days=30)
Ids = Select[uuid.UUID]


def forget(db: Session) -> int:
    """Every team whose month is over. Returns how many."""
    due = db.scalars(
        select(Team.id).where(
            Team.closed_at < datetime.now(UTC) - KEPT_FOR, Team.forgotten_at.is_(None)
        )
    ).all()
    for team_id in due:
        _forget(db, team_id)
        db.commit()
        logger.info("team_forgotten", extra={"context": {"team_id": str(team_id)}})
    return len(due)


def _forget(db: Session, team_id: uuid.UUID) -> None:
    projects: Ids = select(Project.id).where(Project.team_id == team_id)
    environments: Ids = select(Environment.id).where(Environment.project_id.in_(projects))
    deployments: Ids = select(Deployment.id).where(Deployment.project_id.in_(projects))
    repositories: Ids = select(Repository.id).where(Repository.project_id.in_(projects))
    analyses: Ids = select(RepositoryAnalysis.id).where(
        RepositoryAnalysis.repository_id.in_(repositories)
    )
    runs: Ids = select(AgentRun.id).where(AgentRun.analysis_id.in_(analyses))
    designs: Ids = select(Architecture.id).where(Architecture.project_id.in_(projects))
    channels: Ids = select(NotificationChannel.id).where(NotificationChannel.team_id == team_id)
    servers: Ids = select(Server.id).where(Server.team_id == team_id)

    # nothing points to these
    for table, rows in (
        (EnvironmentVariable, EnvironmentVariable.environment_id.in_(environments)),
        (EnvironmentDomain, EnvironmentDomain.environment_id.in_(environments)),
        (InfrastructureResource, InfrastructureResource.deployment_id.in_(deployments)),
        (Alert, Alert.environment_id.in_(environments)),
        (SiteCheck, SiteCheck.environment_id.in_(environments)),
        (Service, Service.analysis_id.in_(analyses)),
        (Notification, Notification.channel_id.in_(channels)),
        (ServerWork, ServerWork.server_id.in_(servers)),
        (EnvironmentServer, EnvironmentServer.server_id.in_(servers)),
        (ServerQuestion, ServerQuestion.server_id.in_(servers)),
        (BillingAccount, BillingAccount.team_id == team_id),
        (SupportVisit, SupportVisit.team_id == team_id),
        (SupportConsent, SupportConsent.team_id == team_id),
    ):
        db.execute(delete(table).where(rows), execution_options={"synchronize_session": False})

    # the log and the invoices point to these, so they stay without what they held
    nothing = null()
    for change in (
        update(AgentTask)
        .where(AgentTask.agent_run_id.in_(runs))
        .values(input_data=nothing, output_data=nothing, error_message=None),
        update(AgentRun)
        .where(AgentRun.id.in_(runs))
        .values(input_data=nothing, output_data=nothing, error_message=None),
        update(RepositoryAnalysis)
        .where(RepositoryAnalysis.id.in_(analyses))
        .values(analysis_data=nothing, user_answers={}, warnings=[], error_message=None),
        update(ArchitectureVersion)
        .where(ArchitectureVersion.architecture_id.in_(designs))
        .values(architecture_data={}),
        update(DeploymentStep)
        .where(DeploymentStep.deployment_id.in_(deployments))
        .values(input_data=nothing, output_data=nothing, error_message=None),
        update(Approval).where(Approval.deployment_id.in_(deployments)).values(reason=None),
        update(Deployment)
        .where(Deployment.id.in_(deployments))
        .values(
            config={},
            plan_summary=nothing,
            policy_results=nothing,
            outputs=nothing,
            health=nothing,
            destroy_check=nothing,
            image_uri=None,
            error_message=None,
        ),
        update(Environment)
        .where(Environment.id.in_(environments))
        .values(settings={}, secret_arn=None, power_error=None),
        update(Commit)
        .where(Commit.repository_id.in_(repositories))
        .values(message="", author_name=None),
        update(NotificationChannel).where(NotificationChannel.id.in_(channels)).values(name="-"),
        update(Server)
        .where(Server.id.in_(servers))
        .values(facts=nothing, address=None, seen_address=None),
        update(Project).where(Project.id.in_(projects)).values(description=None),
        update(Team).where(Team.id == team_id).values(forgotten_at=datetime.now(UTC)),
    ):
        db.execute(change, execution_options={"synchronize_session": False})
