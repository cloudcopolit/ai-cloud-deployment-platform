from uuid import UUID

from fastapi import APIRouter, Request, status

from app.core.dependencies import DbSession
from app.modules.advice import service
from app.modules.advice.schemas import AdviceList, AdviceRequest, AdviceUse, AdviceUsed
from app.modules.auth.dependencies import CurrentUser

router = APIRouter(prefix="/environments/{environment_id}/advice", tags=["advice"])


@router.post("", response_model=AdviceList)
def read_advice(
    environment_id: UUID, data: AdviceRequest, db: DbSession, user: CurrentUser
) -> AdviceList:
    """Whether it is too small, too large, or runs for nobody, from a week of its numbers."""
    return service.read(db, environment_id, user, data.reading_id)


@router.post("/use", response_model=AdviceUsed, status_code=status.HTTP_201_CREATED)
def use_advice(
    environment_id: UUID, data: AdviceUse, db: DbSession, user: CurrentUser, request: Request
) -> AdviceUsed:
    """Change the settings and make a plan, which waits for approval."""
    return AdviceUsed(deployment_id=service.use(db, environment_id, user, data.changes, request))
