"""Reading deployments. Everything is scoped to the caller's team: others get a 404."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFound
from app.core.permissions import Permission, access_to, get_project_for_user, require
from app.models import (
    Approval,
    AuditLog,
    Commit,
    Deployment,
    DeploymentStep,
    Environment,
    InfrastructureResource,
    Project,
    User,
)
from app.models.deployment import IN_PROGRESS
from app.modules.deployments.schemas import (
    ApprovalRead,
    AuditEntryRead,
    DeployedService,
    DeploymentEnvironment,
    DeploymentRead,
    DeploymentStepRead,
    DeploymentSummary,
    InfrastructureResourceRead,
)
from app.modules.environments.lookup import live_deployment

# waiting for a person counts as finished for whoever polls
MOVING = frozenset(IN_PROGRESS) - {"AWAITING_APPROVAL"}


def deployment_for(
    db: Session,
    deployment_id: uuid.UUID,
    user: User,
    permission: Permission = "view",
    *,
    lock: bool = False,
) -> tuple[Deployment, Project]:
    """``lock`` holds the row until the commit: a decision never races the runner."""
    deployment = db.get(Deployment, deployment_id, with_for_update=lock or None)
    project = db.get(Project, deployment.project_id) if deployment else None
    if deployment is None or project is None:
        raise NotFound("Deployment not found.")
    require(
        db,
        user,
        project.team_id,
        permission,
        project_id=project.id,
        environment=db.get(Environment, deployment.environment_id),
    )
    return deployment, project


def latest_approval(db: Session, deployment_id: uuid.UUID) -> Approval | None:
    return db.scalar(
        select(Approval)
        .where(Approval.deployment_id == deployment_id)
        .order_by(Approval.requested_at.desc(), Approval.id.desc())
        .limit(1)
    )


def _kind(deployment: Deployment) -> str:
    if deployment.rollback_target_id is not None:
        return "rollback"
    return "promotion" if deployment.promoted_from_id is not None else "release"


def _summary(deployment: Deployment, environment: Environment, sha: str) -> DeploymentSummary:
    return DeploymentSummary(
        id=deployment.id,
        project_id=deployment.project_id,
        environment=DeploymentEnvironment(
            id=environment.id,
            name=environment.name,
            size=environment.size,
        ),
        status=deployment.status,
        terminal=deployment.status not in MOVING,
        kind=_kind(deployment),
        commit_sha=sha,
        created_at=deployment.created_at,
        completed_at=deployment.completed_at,
        created_by=deployment.created_by,
        monthly_cost_usd=(deployment.cost_estimate or {}).get("monthly_total"),
        error_code=deployment.error_code,
        error_message=deployment.error_message,
    )


def _services(config: dict[str, Any]) -> list[DeployedService]:
    commands = {c["service"]: c["command"] for c in config.get("release_commands") or []}
    services = config.get("variables", {}).get("services") or {}
    return [
        DeployedService(
            name=name,
            image_uri=service.get("image"),
            path=service.get("path"),
            command=" ".join(service["command"]) if service.get("command") else None,
            release_command=commands.get(name),
            cpu=service["cpu"],
            memory=service["memory"],
            min_tasks=service["min_tasks"],
            max_tasks=service["max_tasks"],
        )
        for name, service in services.items()
    ]


def _without_details(full: DeploymentRead) -> DeploymentRead:
    """For people who may know that something happened here, and not what is inside."""
    steps = [step.model_copy(update={"output_data": None}) for step in full.steps]
    return full.model_copy(
        update={
            "details_hidden": True,
            "steps": steps,
            "resources": [],
            "outputs": None,
            "health": None,
            "sessions": [],
        }
    )


def read(db: Session, deployment: Deployment, user: User) -> DeploymentRead:
    environment = db.get(Environment, deployment.environment_id)
    commit = db.get(Commit, deployment.commit_id)
    assert environment is not None  # noqa: S101 - foreign keys guarantee both
    assert commit is not None  # noqa: S101
    steps = db.scalars(
        select(DeploymentStep)
        .where(DeploymentStep.deployment_id == deployment.id)
        .order_by(DeploymentStep.step_order)
    ).all()
    resources = db.scalars(
        select(InfrastructureResource)
        .where(InfrastructureResource.deployment_id == deployment.id)
        .order_by(InfrastructureResource.resource_type, InfrastructureResource.resource_name)
    ).all()
    approval = latest_approval(db, deployment.id)
    live = live_deployment(db, deployment.environment_id)
    config = deployment.config or {}
    variables = config.get("variables", {})
    project = db.get_one(Project, deployment.project_id)
    access = access_to(db, user, project.team_id, project_id=project.id, environment=environment)
    full = DeploymentRead(
        **_summary(deployment, environment, commit.sha).model_dump(),
        repository_id=deployment.repository_id,
        commit_id=deployment.commit_id,
        architecture_version_id=deployment.architecture_version_id,
        analysis_id=deployment.analysis_id,
        cancel_requested=deployment.cancel_requested,
        aws_account_id=deployment.aws_account_id,
        server_id=deployment.server_id,
        server_name=(variables.get("server") or {}).get("name"),
        promoted_from_id=deployment.promoted_from_id,
        rolled_back_from_id=deployment.rolled_back_from_id,
        rollback_target_id=deployment.rollback_target_id,
        trigger_type=deployment.trigger_type,
        started_at=deployment.started_at,
        from_repository=bool(config.get("recipes")),
        services=_services(config),
        site=(variables.get("site") or {}).get("release"),
        region=variables.get("region"),
        access="private" if variables.get("allowed_cidrs") else "public",
        allowed_cidrs=variables.get("allowed_cidrs") or [],
        domain=(variables.get("domain") or {}).get("name"),
        monthly_budget_usd=config.get("monthly_budget_usd"),
        plan_hash=deployment.plan_hash,
        plan_summary=deployment.plan_summary,
        cost_estimate=deployment.cost_estimate,
        policy_results=deployment.policy_results,
        outputs=deployment.outputs,
        health=deployment.health,
        destroy_check=deployment.destroy_check,
        sessions=deployment.sessions or [],
        url=(deployment.outputs or {}).get("url")
        if live is not None and live.id == deployment.id
        else None,
        steps=[DeploymentStepRead.model_validate(s) for s in steps],
        approval=ApprovalRead.model_validate(approval) if approval else None,
        resources=[InfrastructureResourceRead.model_validate(r) for r in resources],
        permissions=sorted(access.permissions),
    )
    return full if "details" in access.permissions else _without_details(full)


def get_deployment(db: Session, deployment_id: uuid.UUID, user: User) -> DeploymentRead:
    deployment, _ = deployment_for(db, deployment_id, user)
    return read(db, deployment, user)


def list_deployments(
    db: Session, project_id: uuid.UUID, user: User, environment_id: uuid.UUID | None = None
) -> list[DeploymentSummary]:
    get_project_for_user(db, user, project_id)
    query = (
        select(Deployment, Environment, Commit.sha)
        .join(Environment, Environment.id == Deployment.environment_id)
        .join(Commit, Commit.id == Deployment.commit_id)
        .where(Deployment.project_id == project_id)
        .order_by(Deployment.created_at.desc(), Deployment.id.desc())
        .limit(50)
    )
    if environment_id is not None:
        query = query.where(Deployment.environment_id == environment_id)
    return [_summary(d, environment, sha) for d, environment, sha in db.execute(query)]


def deployment_audit(db: Session, deployment_id: uuid.UUID, user: User) -> list[AuditEntryRead]:
    deployment, project = deployment_for(db, deployment_id, user, "details")
    place = str(deployment.aws_account_id or deployment.server_id)
    rows = db.scalars(
        select(AuditLog)
        .where(
            AuditLog.team_id == project.team_id,
            AuditLog.target_id.in_([str(deployment.id), place]),
        )
        .order_by(AuditLog.created_at)
    ).all()
    return [AuditEntryRead.model_validate(r) for r in rows]
