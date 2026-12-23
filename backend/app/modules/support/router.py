from uuid import UUID

from fastapi import APIRouter, Request, Response, status

from app.core.dependencies import DbSession
from app.core.security import ACCESS_COOKIE, set_access_cookie
from app.modules.auth import sessions
from app.modules.auth.dependencies import SignedInPerson
from app.modules.support import service
from app.modules.support.schemas import ConsentGive, DoorKey, Entered, SupportRead

router = APIRouter(tags=["support"])


@router.get("/teams/{team_id}/support", response_model=SupportRead)
def read_support(team_id: UUID, db: DbSession, user: SignedInPerson) -> SupportRead:
    return service.read(db, team_id, user)


@router.put("/teams/{team_id}/support", response_model=SupportRead)
def allow_support(
    team_id: UUID, data: ConsentGive, db: DbSession, user: SignedInPerson, request: Request
) -> SupportRead:
    """CloudPilot's staff may look at the team's pages for so many hours, and change nothing."""
    return service.allow(db, team_id, user, data.hours, request)


@router.delete("/teams/{team_id}/support", response_model=SupportRead)
def end_support(
    team_id: UUID, db: DbSession, user: SignedInPerson, request: Request
) -> SupportRead:
    return service.stop(db, team_id, user, request)


@router.post("/support/enter", response_model=Entered)
def enter(data: DoorKey, db: DbSession, request: Request, response: Response) -> Entered:
    """Staff come in with a key that the console gave them for one minute."""
    key, team_id = service.enter(db, data.key)
    # whoever was signed in in this browser is not any more
    sessions.end(db, request.cookies.get(ACCESS_COOKIE))
    set_access_cookie(response, key, int(service.VISIT.total_seconds()))
    return Entered(team_id=team_id)


@router.post("/support/leave", status_code=status.HTTP_204_NO_CONTENT)
def leave(db: DbSession, request: Request, response: Response) -> None:
    service.leave(db, request.cookies.get(ACCESS_COOKIE))
    response.delete_cookie(ACCESS_COOKIE, path="/")
