from uuid import UUID

from fastapi import APIRouter, Request, status

from app.core.dependencies import DbSession
from app.modules.auth.dependencies import CurrentUser, SignedInPerson
from app.modules.servers import service
from app.modules.servers.schemas import InstallCommand, ServerCreate, ServerRead, ServerUpdate

router = APIRouter(tags=["servers"])


@router.get("/teams/{team_id}/servers", response_model=list[ServerRead])
def list_servers(team_id: UUID, db: DbSession, user: CurrentUser) -> list[ServerRead]:
    return service.list_servers(db, team_id, user)


@router.post(
    "/teams/{team_id}/servers", response_model=InstallCommand, status_code=status.HTTP_201_CREATED
)
def add_server(
    team_id: UUID, data: ServerCreate, db: DbSession, user: SignedInPerson, request: Request
) -> InstallCommand:
    """The answer holds the command to run on the server. It is shown once."""
    return service.add_server(db, team_id, user, data, request)


@router.get("/servers/{server_id}", response_model=ServerRead)
def get_server(server_id: UUID, db: DbSession, user: CurrentUser) -> ServerRead:
    return service.get_server(db, server_id, user)


@router.patch("/servers/{server_id}", response_model=ServerRead)
def update_server(
    server_id: UUID, data: ServerUpdate, db: DbSession, user: SignedInPerson, request: Request
) -> ServerRead:
    return service.update_server(db, server_id, user, data, request)


@router.post("/servers/{server_id}/install-command", response_model=InstallCommand)
def renew_install_command(
    server_id: UUID, db: DbSession, user: SignedInPerson, request: Request
) -> InstallCommand:
    return service.new_command(db, server_id, user, request)


@router.delete("/servers/{server_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_server(server_id: UUID, db: DbSession, user: SignedInPerson, request: Request) -> None:
    """The server's access ends at once; what runs on it goes on running."""
    service.revoke_server(db, server_id, user, request)
