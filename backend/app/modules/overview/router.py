from uuid import UUID

from fastapi import APIRouter

from app.core.dependencies import DbSession
from app.modules.auth.dependencies import CurrentUser
from app.modules.overview import service
from app.modules.overview.schemas import OverviewRead

router = APIRouter(tags=["overview"])


@router.get("/overview", response_model=OverviewRead)
def get_overview(db: DbSession, user: CurrentUser, project_id: UUID | None = None) -> OverviewRead:
    """What waits for a decision, what needs a look, and how every environment is doing."""
    return service.read(db, user, project_id)
