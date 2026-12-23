import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request, status
from fastapi.responses import RedirectResponse

from app.core.config import settings
from app.core.dependencies import DbSession
from app.core.errors import BadRequest, CloudPilotError
from app.modules.auth.dependencies import CurrentUser, SignedInPerson
from app.modules.code import service
from app.modules.code.schemas import CodeAccess, ConnectAddress, ConnectStart, RemoteProject

logger = logging.getLogger("cloudpilot.code")
router = APIRouter(tags=["code"])


@router.get("/teams/{team_id}/gitlab", response_model=CodeAccess)
def get_access(team_id: UUID, db: DbSession, user: CurrentUser) -> CodeAccess:
    """Your GitLab account in this team; those of everybody for people who manage it."""
    return service.read(db, team_id, user)


@router.post("/teams/{team_id}/gitlab", response_model=ConnectAddress)
def start(team_id: UUID, data: ConnectStart, db: DbSession, user: SignedInPerson) -> ConnectAddress:
    """Where the browser goes to connect an account, or to allow more or less with it."""
    return ConnectAddress(url=service.start(db, team_id, user, data))


@router.get("/gitlab/callback", include_in_schema=False)
def finish(
    db: DbSession, user: SignedInPerson, request: Request, code: str = "", state: str = ""
) -> RedirectResponse:
    """Where GitLab sends the browser back to."""
    try:
        if not code:
            raise BadRequest("GitLab was not connected.")
        page = service.finish(db, user, code, state, request)
    except CloudPilotError as exc:
        logger.info("gitlab_not_connected", extra={"context": {"why": exc.message}})
        return RedirectResponse(f"{settings.frontend_url}/dashboard?gitlab=failed", 303)
    return RedirectResponse(f"{settings.frontend_url}{page}", 303)


@router.get("/teams/{team_id}/gitlab/projects", response_model=list[RemoteProject])
def list_projects(
    team_id: UUID,
    db: DbSession,
    user: SignedInPerson,
    search: Annotated[str, Query(max_length=100)] = "",
) -> list[RemoteProject]:
    return service.projects(db, team_id, user, search)


@router.delete("/teams/{team_id}/gitlab/{connection_id}", status_code=status.HTTP_204_NO_CONTENT)
def disconnect(
    team_id: UUID, connection_id: UUID, db: DbSession, user: SignedInPerson, request: Request
) -> None:
    service.disconnect(db, team_id, connection_id, user, request)
