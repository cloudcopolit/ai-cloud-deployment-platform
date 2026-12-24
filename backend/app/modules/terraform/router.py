from uuid import UUID

from fastapi import APIRouter, Response

from app.core.dependencies import DbSession
from app.modules.auth.dependencies import CurrentUser
from app.modules.terraform import service
from app.modules.terraform.schemas import CodeRead

router = APIRouter(tags=["infrastructure as code"])

DESIGN = "/architectures/{architecture_id}/versions/{version_number}/code"
DEPLOYMENT = "/deployments/{deployment_id}/code"
ARCHIVE = {200: {"content": {"application/zip": {}}, "description": "The code as an archive"}}


def _archive(code: CodeRead) -> Response:
    return Response(
        service.as_archive(code),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{code.name}.zip"'},
    )


@router.get(DESIGN, response_model=CodeRead)
def read_code_of_design(
    architecture_id: UUID, version_number: int, db: DbSession, user: CurrentUser
) -> CodeRead:
    """The design as OpenTofu code, in the smallest size."""
    return service.code_of_design(db, architecture_id, version_number, user)


@router.get(f"{DESIGN}.zip", response_class=Response, responses=ARCHIVE)  # type: ignore[arg-type]
def download_code_of_design(
    architecture_id: UUID, version_number: int, db: DbSession, user: CurrentUser
) -> Response:
    return _archive(service.code_of_design(db, architecture_id, version_number, user))


@router.get(DEPLOYMENT, response_model=CodeRead)
def read_code_of_deployment(deployment_id: UUID, db: DbSession, user: CurrentUser) -> CodeRead:
    """What this deployment applied, as OpenTofu code with its sizes, values and images."""
    return service.code_of_deployment(db, deployment_id, user)


@router.get(f"{DEPLOYMENT}.zip", response_class=Response, responses=ARCHIVE)  # type: ignore[arg-type]
def download_code_of_deployment(deployment_id: UUID, db: DbSession, user: CurrentUser) -> Response:
    return _archive(service.code_of_deployment(db, deployment_id, user))
