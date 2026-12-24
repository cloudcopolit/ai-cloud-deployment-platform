"""What people decide about a deployment: approve or reject a plan, apply it, cancel it, destroy
the environment. Every decision locks its row, so it never races the runner."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.actors import Actors
from app.core.config import settings
from app.core.errors import BadRequest, Conflict, Forbidden
from app.core.permissions import access_to, needs_second_factor
from app.core.ratelimit import limit_team
from app.core.switches import require_on
from app.deploy import sharing
from app.deploy.jobs import BEFORE_APPLY, CANCELLABLE, close, revoke_approvals
from app.models import (
    Approval,
    Deployment,
    DeploymentStep,
    Environment,
    Project,
    ServerWork,
    User,
)
from app.modules.aws_accounts.access import require_place
from app.modules.deployments.queries import (
    approval_read,
    deployment_for,
    latest_approval,
    read,
)
from app.modules.deployments.schemas import (
    ApprovalDecisionRequest,
    ApprovalRead,
    DeploymentRead,
    DestroyRequest,
)
from app.modules.environments.lookup import applied_deployment, environment_for, in_progress


def _now() -> datetime:
    return datetime.now(UTC)


def _steps(db: Session, deployment_id: uuid.UUID) -> dict[str, DeploymentStep]:
    rows = db.scalars(select(DeploymentStep).where(DeploymentStep.deployment_id == deployment_id))
    return {row.step_type: row for row in rows}


def _require_a_part_in_it(
    db: Session, deployment: Deployment, project: Project, user: User
) -> None:
    """An approved plan is started by whoever asked for it or whoever may approve it."""
    environment = db.get_one(Environment, deployment.environment_id)
    access = access_to(db, user, project.team_id, project_id=project.id, environment=environment)
    if not access.permissions & {"deploy", "approve"}:
        raise Forbidden("Your role may not start a deployment here.")


def decide_approval(
    db: Session,
    deployment_id: uuid.UUID,
    user: User,
    data: ApprovalDecisionRequest,
    request: Request | None = None,
) -> ApprovalRead:
    deployment, project = deployment_for(db, deployment_id, user, "approve", lock=True)
    limit_team(db, project.team_id, "deploy_approve")
    if deployment.status != "AWAITING_APPROVAL":
        raise Conflict(f"Nothing to approve: the deployment is {deployment.status}.")
    if data.plan_hash != deployment.plan_hash:
        audit.record(
            db,
            team_id=project.team_id,
            action="APPROVAL_REFUSED_HASH_MISMATCH",
            target_type="deployment",
            target_id=deployment.id,
            actor_user_id=user.id,
            plan_hash=data.plan_hash,
            request=audit.request_info(request),
            details={"current_plan_hash": deployment.plan_hash},
        )
        db.commit()
        raise Conflict(
            "The plan changed since you reviewed it; review the current plan and approve that one."
        )
    now, approved = _now(), data.decision == "APPROVED"
    info = audit.request_info(request)
    if approved:
        require_on(db, "deployments", project.team_id)
    environment = db.get_one(Environment, deployment.environment_id)
    if approved and environment.four_eyes and deployment.created_by == user.id:
        raise Forbidden(
            f"{environment.name} needs two people: somebody else has to approve what you asked for."
        )
    if approved and environment.second_factor:
        needs_second_factor(user, f"Approving for {environment.name}")
    revoke_approvals(db, deployment.id)
    approval = Approval(
        deployment_id=deployment.id,
        requested_by=deployment.created_by or user.id,
        approved_by=user.id,
        approved_with=info.token,
        status=data.decision,
        reason=data.reason,
        decided_at=now,
        plan_hash=deployment.plan_hash,
        expires_at=now + timedelta(hours=settings.deploy_approval_ttl_hours) if approved else None,
    )
    db.add(approval)
    step = _steps(db, deployment.id)["APPROVAL"]
    if not approved:
        close(db, deployment, code="REJECTED", message="The plan was rejected.")
    step.status = "SUCCESS" if approved else "FAILED"
    step.started_at, step.completed_at = step.started_at or now, now
    audit.record(
        db,
        team_id=project.team_id,
        action="DEPLOYMENT_APPROVED" if approved else "DEPLOYMENT_REJECTED",
        target_type="deployment",
        target_id=deployment.id,
        actor_user_id=user.id,
        plan_hash=deployment.plan_hash,
        request=info,
        details={
            "reason": data.reason,
            "self_approval": deployment.created_by == user.id,
            "expires_at": approval.expires_at.isoformat() if approval.expires_at else None,
        },
    )
    db.commit()
    db.refresh(approval)
    return approval_read(approval, Actors(db, [user.id], user))


def apply_deployment(
    db: Session, deployment_id: uuid.UUID, user: User, request: Request | None = None
) -> DeploymentRead:
    deployment, project = deployment_for(db, deployment_id, user, "view", lock=True)
    _require_a_part_in_it(db, deployment, project, user)
    require_place(db.get_one(Environment, deployment.environment_id))
    approval = latest_approval(db, deployment.id)
    if approval is None or approval.status not in {"APPROVED", "CONSUMED"}:
        raise Forbidden(
            "Deployment requires explicit human approval of the current plan before apply."
        )
    if deployment.status != "AWAITING_APPROVAL":
        raise Conflict(f"Cannot apply: the deployment is {deployment.status}.")
    if approval.status == "CONSUMED" or approval.consumed_at is not None:
        raise Conflict("This approval was already used; plan and approve again.")
    if approval.expires_at is not None and approval.expires_at < _now():
        approval.status = "EXPIRED"
        db.commit()
        raise Conflict("The approval expired; approve the plan again.")
    if approval.plan_hash != deployment.plan_hash:
        raise Conflict("The approval is for a different plan; approve the current plan.")
    limit_team(db, project.team_id, "deploy_apply")
    deployment.status = "APPLY_QUEUED"
    deployment.error_code = deployment.error_message = None
    deployment.completed_at = None
    audit.record(
        db,
        team_id=project.team_id,
        action="APPLY_REQUESTED",
        target_type="deployment",
        target_id=deployment.id,
        actor_user_id=user.id,
        plan_hash=deployment.plan_hash,
        request=audit.request_info(request),
    )
    db.commit()
    return read(db, deployment, user)


def _is_being_destroyed(db: Session, deployment: Deployment) -> bool:
    """A server has the order to remove everything, or will fetch it in a moment."""
    kind = db.scalar(
        select(ServerWork.kind)
        .where(ServerWork.deployment_id == deployment.id)
        .order_by(ServerWork.created_at.desc())
        .limit(1)
    )
    return deployment.status == "SERVER_QUEUED" and kind == "DESTROY"


def cancel_deployment(
    db: Session, deployment_id: uuid.UUID, user: User, request: Request | None = None
) -> DeploymentRead:
    deployment, project = deployment_for(db, deployment_id, user, "deploy", lock=True)
    was = deployment.status
    if was in BEFORE_APPLY:
        deployment.cancel_requested = True
    elif was in CANCELLABLE and not _is_being_destroyed(db, deployment):
        close(db, deployment, code="CANCELLED", message="Cancelled before anything changed.")
    else:
        raise Conflict(f"Too late to cancel: the deployment is {was}.")
    audit.record(
        db,
        team_id=project.team_id,
        action="DEPLOYMENT_CANCELLED",
        target_type="deployment",
        target_id=deployment.id,
        actor_user_id=user.id,
        request=audit.request_info(request),
        details={"status": was},
    )
    db.commit()
    return read(db, deployment, user)


def destroy_environment(
    db: Session,
    environment_id: uuid.UUID,
    user: User,
    data: DestroyRequest,
    request: Request | None = None,
) -> DeploymentRead:
    """Remove everything the environment has. The newest applied deployment carries the
    work and its proof."""
    environment, project = environment_for(db, environment_id, user, "environments")
    require_place(environment)
    if data.confirm != environment.name:
        raise BadRequest(f"Type the environment's name, {environment.name}, to destroy it.")
    if environment.protected:
        raise Conflict(
            f"{environment.name} is protected. An owner can lift the protection in its settings."
        )
    if environment.second_factor:
        needs_second_factor(user, f"Destroying {environment.name}")
    newest = applied_deployment(db, environment.id)
    if newest is None:
        raise Conflict("Nothing is deployed in this environment.")
    sharing.nobody_else_there(db, environment)
    current = in_progress(db, environment.id)
    if current is not None:
        if current.status != "AWAITING_APPROVAL":
            raise Conflict("Another deployment is changing this environment; wait for it.")
        close(db, current, code="SUPERSEDED", message="The environment is being destroyed.")
        db.flush()
    limit_team(db, project.team_id, "deploy_destroy")
    start_destroying(db, environment, project, newest, user=user, request=request)
    db.commit()
    return read(db, newest, user)


def start_destroying(
    db: Session,
    environment: Environment,
    project: Project,
    newest: Deployment,
    *,
    user: User | None = None,
    request: Request | None = None,
    reason: str | None = None,
) -> None:
    """Queue it. ``user`` is None when a rule did it that somebody allowed in advance. The caller
    checked the rights, that nothing else is changing the environment, and commits."""
    db.refresh(newest, with_for_update=True)
    newest.status = "DESTROY_QUEUED"
    newest.error_code = newest.error_message = None
    newest.completed_at = None
    audit.record(
        db,
        team_id=project.team_id,
        action="DESTROY_REQUESTED",
        target_type="deployment",
        target_id=newest.id,
        actor_user_id=user.id if user else None,
        request=audit.request_info(request),
        details={"environment": environment.name, **({"reason": reason} if reason else {})},
    )
