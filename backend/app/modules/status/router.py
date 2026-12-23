from fastapi import APIRouter

from app.core.dependencies import DbSession
from app.modules.status import service
from app.modules.status.schemas import StatusRead

router = APIRouter(tags=["status"])


@router.get("/status", response_model=StatusRead)
def read_status(db: DbSession) -> StatusRead:
    """How CloudPilot itself is doing. Open to everybody."""
    return service.read(db)
