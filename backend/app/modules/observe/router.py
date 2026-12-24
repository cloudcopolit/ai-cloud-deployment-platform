from uuid import UUID

from fastapi import APIRouter, Request

from app.core.dependencies import DbSession
from app.modules.auth.dependencies import CurrentUser
from app.modules.observe import service
from app.modules.observe.schemas import LogsRequest, MetricsRequest, Reading

router = APIRouter(tags=["observe"])


@router.post("/environments/{environment_id}/logs", response_model=Reading)
def read_logs(
    environment_id: UUID,
    data: LogsRequest,
    db: DbSession,
    user: CurrentUser,
    request: Request,
) -> Reading:
    """What the application said. A POST because a search term does not belong into an address."""
    return service.read_logs(db, environment_id, user, data, request)


@router.post("/environments/{environment_id}/metrics", response_model=Reading)
def read_metrics(
    environment_id: UUID, data: MetricsRequest, db: DbSession, user: CurrentUser
) -> Reading:
    return service.read_metrics(db, environment_id, user, data)


@router.get("/readings/{reading_id}", response_model=Reading)
def collect_reading(reading_id: UUID, db: DbSession, user: CurrentUser) -> Reading:
    """The answer of a server that was asked before. It can be read once."""
    return service.collect(db, reading_id, user)
