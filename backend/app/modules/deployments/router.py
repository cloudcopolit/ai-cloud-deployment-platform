from uuid import UUID

from fastapi import APIRouter, Request, status

from app.core.dependencies import DbSession
from app.modules.auth.dependencies import CurrentUser
from app.modules.deployments import decisions, queries, service
from app.modules.deployments.schemas import (
    ApprovalDecisionRequest,
    ApprovalRead,
    AuditEntryRead,
    DeploymentCreateRequest,
    DeploymentRead,
    DeploymentSummary,
    DestroyRequest,
    PromoteDeploymentRequest,
    RollbackDeploymentRequest,
)

router = APIRouter(tags=["deployments"])


@router.post(
    "/projects/{project_id}/deployments",
    response_model=DeploymentRead,
    status_code=status.HTTP_201_CREATED,
)
def create_deployment(
    project_id: UUID,
    data: DeploymentCreateRequest,
    db: DbSession,
    user: CurrentUser,
    request: Request,
) -> DeploymentRead:
    """Queues the build and the plan. Nothing in AWS runs until the plan is approved and applied."""
    return service.create_deployment(db, project_id, user, data, request)


@router.get("/projects/{project_id}/deployments", response_model=list[DeploymentSummary])
def list_deployments(
    project_id: UUID, db: DbSession, user: CurrentUser, environment_id: UUID | None = None
) -> list[DeploymentSummary]:
    return queries.list_deployments(db, project_id, user, environment_id)


@router.get("/deployments/{deployment_id}", response_model=DeploymentRead)
def get_deployment(deployment_id: UUID, db: DbSession, user: CurrentUser) -> DeploymentRead:
    return queries.get_deployment(db, deployment_id, user)


@router.get("/deployments/{deployment_id}/audit", response_model=list[AuditEntryRead])
def get_deployment_audit(
    deployment_id: UUID, db: DbSession, user: CurrentUser
) -> list[AuditEntryRead]:
    return queries.deployment_audit(db, deployment_id, user)


@router.post("/deployments/{deployment_id}/approve", response_model=ApprovalRead)
def approve_or_reject_deployment(
    deployment_id: UUID,
    data: ApprovalDecisionRequest,
    db: DbSession,
    user: CurrentUser,
    request: Request,
) -> ApprovalRead:
    """ADMIN/OWNER only; the request must carry the hash of the plan that was reviewed."""
    return decisions.decide_approval(db, deployment_id, user, data, request)


@router.post("/deployments/{deployment_id}/apply", response_model=DeploymentRead)
def apply_deployment(
    deployment_id: UUID, db: DbSession, user: CurrentUser, request: Request
) -> DeploymentRead:
    return decisions.apply_deployment(db, deployment_id, user, request)


@router.post("/deployments/{deployment_id}/cancel", response_model=DeploymentRead)
def cancel_deployment(
    deployment_id: UUID, db: DbSession, user: CurrentUser, request: Request
) -> DeploymentRead:
    """Stops a deployment that nobody works on yet."""
    return decisions.cancel_deployment(db, deployment_id, user, request)


@router.post(
    "/deployments/{deployment_id}/promote",
    response_model=DeploymentRead,
    status_code=status.HTTP_201_CREATED,
)
def promote_deployment(
    deployment_id: UUID,
    data: PromoteDeploymentRequest,
    db: DbSession,
    user: CurrentUser,
    request: Request,
) -> DeploymentRead:
    """Plans the same release in another environment, with its own approval."""
    return service.promote_deployment(db, deployment_id, user, data, request)


@router.post(
    "/environments/{environment_id}/rollback",
    response_model=DeploymentRead,
    status_code=status.HTTP_201_CREATED,
)
def rollback_environment(
    environment_id: UUID,
    data: RollbackDeploymentRequest,
    db: DbSession,
    user: CurrentUser,
    request: Request,
) -> DeploymentRead:
    """Plans an earlier release again: image, variables and secret version together."""
    return service.rollback_environment(db, environment_id, user, data, request)


@router.post("/environments/{environment_id}/destroy", response_model=DeploymentRead)
def destroy_environment(
    environment_id: UUID, data: DestroyRequest, db: DbSession, user: CurrentUser, request: Request
) -> DeploymentRead:
    """Removes the environment's infrastructure and proves that nothing is left."""
    return decisions.destroy_environment(db, environment_id, user, data, request)
