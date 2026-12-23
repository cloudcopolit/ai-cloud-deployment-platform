from typing import Literal
from uuid import UUID

from cloudpilot_ai.architecture.reasons import DesignReasons
from fastapi import APIRouter, Query, status

from app.core.dependencies import DbSession
from app.modules.architectures import service
from app.modules.architectures.schemas import (
    ArchitectureClarifyRequest,
    ArchitectureClarifyResponse,
    ArchitectureEditRequest,
    ArchitectureEditResponse,
    ArchitectureGenerateRequest,
    ArchitectureRead,
    ArchitectureTemplateResponse,
    ArchitectureVersionRead,
)
from app.modules.auth.dependencies import CurrentUser, SignedInPerson

router = APIRouter(tags=["architectures"])


@router.post(
    "/analyses/{analysis_id}/architectures",
    response_model=ArchitectureVersionRead,
    status_code=status.HTTP_201_CREATED,
)
def generate_architecture_from_analysis(
    analysis_id: UUID,
    db: DbSession,
    user: CurrentUser,
    data: ArchitectureGenerateRequest | None = None,
) -> ArchitectureVersionRead:
    payload = data or ArchitectureGenerateRequest()
    return service.generate_architecture_proposal(db, analysis_id, user, payload)


@router.get(
    "/projects/{project_id}/architectures",
    response_model=list[ArchitectureRead],
)
def get_project_architectures(
    project_id: UUID, db: DbSession, user: CurrentUser
) -> list[ArchitectureRead]:
    return service.list_project_architectures(db, project_id, user)


@router.post(
    "/architectures/clarify",
    response_model=ArchitectureClarifyResponse,
)
def clarify_architecture_workload(
    data: ArchitectureClarifyRequest,
    db: DbSession,
    user: SignedInPerson,
) -> ArchitectureClarifyResponse:
    _ = user
    return service.clarify_workload_requirements(db, data)


@router.post(
    "/architectures/{architecture_id}/versions/{version_number}/edit",
    response_model=ArchitectureEditResponse,
)
def edit_architecture_version_endpoint(
    architecture_id: UUID,
    version_number: int,
    data: ArchitectureEditRequest,
    db: DbSession,
    user: CurrentUser,
) -> ArchitectureEditResponse:
    return service.edit_architecture_version(db, architecture_id, version_number, user, data)


@router.get(
    "/architectures/{architecture_id}/versions/{version_number}/template",
    response_model=ArchitectureTemplateResponse,
)
def get_architecture_template_endpoint(
    architecture_id: UUID,
    version_number: int,
    db: DbSession,
    user: CurrentUser,
    use_sam: bool = Query(default=False),
    format: Literal["cloudformation", "sam", "terraform", "ansible"] = Query(
        default="cloudformation"
    ),
    network_mode: Literal["managed", "external"] = Query(default="managed"),
) -> ArchitectureTemplateResponse:
    return service.get_architecture_template(
        db,
        architecture_id,
        version_number,
        user,
        use_sam=use_sam,
        format=format,
        network_mode=network_mode,
    )


@router.get("/architectures/{architecture_id}/versions/{version_number}/reasons")
def explain_architecture_version(
    architecture_id: UUID, version_number: int, db: DbSession, user: CurrentUser
) -> DesignReasons:
    return service.explain_version(db, architecture_id, version_number, user)


@router.get(
    "/architectures/{architecture_id}/versions/{version_number}",
    response_model=ArchitectureVersionRead,
)
def get_architecture_version_detail(
    architecture_id: UUID,
    version_number: int,
    db: DbSession,
    user: CurrentUser,
) -> ArchitectureVersionRead:
    return service.get_architecture_version(db, architecture_id, version_number, user)
