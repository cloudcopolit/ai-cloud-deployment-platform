from uuid import UUID

from fastapi import APIRouter, Request, status

from app.core.dependencies import DbSession
from app.modules.auth.dependencies import CurrentUser
from app.modules.previews import service
from app.modules.previews.schemas import PreviewRead, PreviewRule, PreviewsRead

router = APIRouter(tags=["previews"])


@router.get("/projects/{project_id}/previews", response_model=list[PreviewRead])
def list_previews(project_id: UUID, db: DbSession, user: CurrentUser) -> list[PreviewRead]:
    return service.of_project(db, project_id, user)


@router.get("/environments/{environment_id}/previews", response_model=PreviewsRead)
def read_previews(environment_id: UUID, db: DbSession, user: CurrentUser) -> PreviewsRead:
    """The rule for copies of this environment, and the ones that exist."""
    return service.read(db, environment_id, user)


@router.put("/environments/{environment_id}/previews", response_model=PreviewsRead)
def set_previews(
    environment_id: UUID, rule: PreviewRule, db: DbSession, user: CurrentUser, request: Request
) -> PreviewsRead:
    return service.set_rule(db, environment_id, user, rule, request)


@router.post("/environments/{environment_id}/keep", response_model=PreviewRead)
def keep(environment_id: UUID, db: DbSession, user: CurrentUser, request: Request) -> PreviewRead:
    """The copy for a pull request stays a few days longer."""
    return service.keep(db, environment_id, user, request)


@router.post("/environments/{environment_id}/end", status_code=status.HTTP_202_ACCEPTED)
def end(environment_id: UUID, db: DbSession, user: CurrentUser, request: Request) -> None:
    """Remove the copy for a pull request now, with everything in it."""
    service.end_now(db, environment_id, user, request)
