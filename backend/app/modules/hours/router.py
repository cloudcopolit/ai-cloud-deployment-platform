from uuid import UUID

from fastapi import APIRouter, Request

from app.core.dependencies import DbSession
from app.modules.auth.dependencies import CurrentUser
from app.modules.hours import service
from app.modules.hours.schemas import AwakeRequest, HoursRead, WorkingHours

router = APIRouter(prefix="/environments/{environment_id}", tags=["working hours"])


@router.get("/hours", response_model=HoursRead)
def read_hours(environment_id: UUID, db: DbSession, user: CurrentUser) -> HoursRead:
    return service.read(db, environment_id, user)


@router.post("/hours/estimate", response_model=HoursRead)
def estimate_hours(
    environment_id: UUID, rule: WorkingHours, db: DbSession, user: CurrentUser
) -> HoursRead:
    """What this rule would save. Nothing is stored."""
    return service.read(db, environment_id, user, like=rule)


@router.put("/hours", response_model=HoursRead)
def set_hours(
    environment_id: UUID, rule: WorkingHours, db: DbSession, user: CurrentUser, request: Request
) -> HoursRead:
    return service.set_rule(db, environment_id, user, rule, request)


@router.post("/awake", response_model=HoursRead)
def stay_awake(
    environment_id: UUID, data: AwakeRequest, db: DbSession, user: CurrentUser, request: Request
) -> HoursRead:
    """Start it now, or keep it on, for some hours."""
    return service.stay_awake(db, environment_id, user, data.hours, request)


@router.delete("/awake", response_model=HoursRead)
def back_to_the_rule(
    environment_id: UUID, db: DbSession, user: CurrentUser, request: Request
) -> HoursRead:
    return service.back_to_the_rule(db, environment_id, user, request)
