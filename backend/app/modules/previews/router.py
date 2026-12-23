from uuid import UUID

from fastapi import APIRouter, Request, status

from app.core.dependencies import DbSession
from app.modules.auth.dependencies import CurrentUser
from app.modules.previews import service
from app.modules.previews.schemas import PreviewRead, PreviewRule, PreviewsRead

router = APIRouter(prefix="/environments/{environment_id}", tags=["previews"])


@router.get("/previews", response_model=PreviewsRead)
def read_previews(environment_id: UUID, db: DbSession, user: CurrentUser) -> PreviewsRead:
    """The rule for copies of this environment, and the ones that exist."""
    return service.read(db, environment_id, user)


@router.put("/previews", response_model=PreviewsRead)
def set_previews(
    environment_id: UUID, rule: PreviewRule, db: DbSession, user: CurrentUser, request: Request
) -> PreviewsRead:
    return service.set_rule(db, environment_id, user, rule, request)


@router.post("/keep", response_model=PreviewRead)
def keep(environment_id: UUID, db: DbSession, user: CurrentUser, request: Request) -> PreviewRead:
    """The copy for a pull request stays a few days longer."""
    return service.keep(db, environment_id, user, request)


@router.post("/end", status_code=status.HTTP_202_ACCEPTED)
def end(environment_id: UUID, db: DbSession, user: CurrentUser, request: Request) -> None:
    """Remove the copy for a pull request now, with everything in it."""
    service.end_now(db, environment_id, user, request)
