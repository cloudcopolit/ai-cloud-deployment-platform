from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request, status

from app.core.dependencies import DbSession
from app.modules.auth.dependencies import CurrentUser, SignedInPerson
from app.modules.environments import detach, domain, service, variables
from app.modules.environments.schemas import (
    AttachedRead,
    DetachedRead,
    DetachRequest,
    DomainRead,
    DomainRequest,
    EnvironmentCreateRequest,
    EnvironmentRead,
    EnvironmentUpdateRequest,
    EstimateRead,
    EstimateRequest,
    SizeRead,
    VariablesRead,
    VariablesUpdateRequest,
)

router = APIRouter(tags=["environments"])


@router.get("/projects/{project_id}/environments", response_model=list[EnvironmentRead])
def list_environments(project_id: UUID, db: DbSession, user: CurrentUser) -> list[EnvironmentRead]:
    return service.list_environments(db, project_id, user)


@router.post(
    "/projects/{project_id}/environments",
    response_model=EnvironmentRead,
    status_code=status.HTTP_201_CREATED,
)
def create_environment(
    project_id: UUID,
    data: EnvironmentCreateRequest,
    db: DbSession,
    user: CurrentUser,
    request: Request,
) -> EnvironmentRead:
    return service.create_environment(db, project_id, user, data, request)


@router.get("/projects/{project_id}/environment-sizes", response_model=list[SizeRead])
def list_sizes(
    project_id: UUID,
    db: DbSession,
    user: CurrentUser,
    region: Annotated[str, Query(max_length=32)] = "us-east-1",
) -> list[SizeRead]:
    return service.list_sizes(db, project_id, user, region)


@router.get("/environments/{environment_id}/estimate", response_model=EstimateRead)
def estimate_environment(environment_id: UUID, db: DbSession, user: CurrentUser) -> EstimateRead:
    """What this environment runs for the project's code, and what that costs."""
    return service.estimate_settings(db, environment_id, user, {})


@router.post("/environments/{environment_id}/estimate", response_model=EstimateRead)
def estimate_settings(
    environment_id: UUID, data: EstimateRequest, db: DbSession, user: CurrentUser
) -> EstimateRead:
    """Price of a change of the settings; nothing is saved."""
    return service.estimate_settings(db, environment_id, user, data.settings)


@router.get("/environments/{environment_id}", response_model=EnvironmentRead)
def get_environment(environment_id: UUID, db: DbSession, user: CurrentUser) -> EnvironmentRead:
    return service.get_environment(db, environment_id, user)


@router.patch("/environments/{environment_id}", response_model=EnvironmentRead)
def update_environment(
    environment_id: UUID,
    data: EnvironmentUpdateRequest,
    db: DbSession,
    user: CurrentUser,
    request: Request,
) -> EnvironmentRead:
    """Partial change of the settings. It reaches AWS with the next approved deployment."""
    return service.update_environment(db, environment_id, user, data, request)


@router.delete("/environments/{environment_id}", status_code=status.HTTP_204_NO_CONTENT)
def archive_environment(
    environment_id: UUID, db: DbSession, user: CurrentUser, request: Request
) -> None:
    service.archive_environment(db, environment_id, user, request)


@router.post("/environments/{environment_id}/detach", response_model=DetachedRead)
def detach_environment(
    environment_id: UUID,
    data: DetachRequest,
    db: DbSession,
    user: SignedInPerson,
    request: Request,
) -> DetachedRead:
    """It goes on running, and CloudPilot no longer looks after it or charges for it."""
    return detach.detach(db, environment_id, user, data.name, request)


@router.post("/environments/{environment_id}/attach", response_model=AttachedRead)
def attach_environment(
    environment_id: UUID, db: DbSession, user: SignedInPerson, request: Request
) -> AttachedRead:
    return AttachedRead(id=detach.attach(db, environment_id, user, request))


@router.get("/projects/{project_id}/detached", response_model=list[DetachedRead])
def list_detached(project_id: UUID, db: DbSession, user: CurrentUser) -> list[DetachedRead]:
    return detach.list_detached(db, project_id, user)


@router.get("/environments/{environment_id}/variables", response_model=VariablesRead)
def read_variables(environment_id: UUID, db: DbSession, user: CurrentUser) -> VariablesRead:
    return variables.read_variables(db, environment_id, user)


@router.put("/environments/{environment_id}/variables", response_model=VariablesRead)
def update_variables(
    environment_id: UUID,
    data: VariablesUpdateRequest,
    db: DbSession,
    user: CurrentUser,
    request: Request,
) -> VariablesRead:
    """Secret values go straight to the customer's AWS Secrets Manager; only names are stored."""
    return variables.update_variables(db, environment_id, user, data, request)


@router.get("/environments/{environment_id}/domain", response_model=DomainRead | None)
def read_domain(environment_id: UUID, db: DbSession, user: CurrentUser) -> DomainRead | None:
    return domain.read_domain(db, environment_id, user)


@router.post(
    "/environments/{environment_id}/domain",
    response_model=DomainRead,
    status_code=status.HTTP_201_CREATED,
)
def set_domain(
    environment_id: UUID, data: DomainRequest, db: DbSession, user: CurrentUser, request: Request
) -> DomainRead:
    return domain.set_domain(db, environment_id, user, data, request)


@router.delete("/environments/{environment_id}/domain", status_code=status.HTTP_204_NO_CONTENT)
def remove_domain(environment_id: UUID, db: DbSession, user: CurrentUser, request: Request) -> None:
    domain.remove_domain(db, environment_id, user, request)
