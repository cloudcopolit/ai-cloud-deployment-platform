from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request, status

from app.core.dependencies import DbSession
from app.modules.auth.dependencies import CurrentUser
from app.modules.billing.costs import by_month
from app.modules.billing.schemas import CostMonth
from app.modules.clients import handover, report, service
from app.modules.clients.schemas import (
    ClientCreate,
    ClientRead,
    ClientUpdate,
    HandoverRead,
    ReportRead,
)

router = APIRouter(tags=["clients"])


@router.get("/teams/{team_id}/clients")
def list_clients(team_id: UUID, db: DbSession, user: CurrentUser) -> list[ClientRead]:
    return service.list_clients(db, team_id, user)


@router.post("/teams/{team_id}/clients", status_code=status.HTTP_201_CREATED)
def add_client(
    team_id: UUID, data: ClientCreate, db: DbSession, user: CurrentUser, request: Request
) -> ClientRead:
    return service.add_client(db, team_id, user, data, request)


@router.get("/clients/{client_id}")
def read_client(client_id: UUID, db: DbSession, user: CurrentUser) -> ClientRead:
    return service.read_client(db, client_id, user)


@router.patch("/clients/{client_id}")
def change_client(
    client_id: UUID, data: ClientUpdate, db: DbSession, user: CurrentUser, request: Request
) -> ClientRead:
    return service.change_client(db, client_id, user, data, request)


@router.delete("/clients/{client_id}", status_code=status.HTTP_204_NO_CONTENT)
def archive_client(client_id: UUID, db: DbSession, user: CurrentUser, request: Request) -> None:
    service.archive_client(db, client_id, user, request)


@router.get("/clients/{client_id}/costs")
def read_costs(
    client_id: UUID,
    db: DbSession,
    user: CurrentUser,
    months: Annotated[int, Query(ge=1, le=24)] = 6,
) -> list[CostMonth]:
    """What AWS cost month by month for the projects of this client, in dollars."""
    client = service.read_client(db, client_id, user)
    return by_month(db, client.team_id, months, client_id=client.id)


@router.get("/clients/{client_id}/report")
def read_report(
    client_id: UUID,
    db: DbSession,
    user: CurrentUser,
    month: Annotated[
        date | None, Query(description="Any day of the month; empty: this one")
    ] = None,
) -> ReportRead:
    return report.read_report(db, client_id, user, month)


@router.get("/projects/{project_id}/handover")
def read_handover(project_id: UUID, db: DbSession, user: CurrentUser) -> HandoverRead:
    return handover.read_handover(db, project_id, user)
