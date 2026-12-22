from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response

from app.core.dependencies import DbSession
from app.modules.audit import service
from app.modules.audit.schemas import AuditActions, AuditPage, AuditVerification
from app.modules.auth.dependencies import CurrentUser

router = APIRouter(prefix="/teams/{team_id}/audit", tags=["audit"])


def _filters(
    actor_id: UUID | None = None,
    action: Annotated[str | None, Query(max_length=48)] = None,
    target_id: Annotated[str | None, Query(max_length=64)] = None,
    since: datetime | None = None,
    until: datetime | None = None,
) -> service.Filters:
    return service.Filters(actor_id, action, target_id, since, until)


Filters = Annotated[service.Filters, Depends(_filters)]


@router.get("", response_model=AuditPage)
def read_audit_log(
    team_id: UUID,
    db: DbSession,
    user: CurrentUser,
    filters: Filters,
    before: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> AuditPage:
    """Newest first."""
    return service.read_page(db, team_id, user, filters, before=before, limit=limit)


@router.get("/actions", response_model=AuditActions)
def list_audit_actions(team_id: UUID, db: DbSession, user: CurrentUser) -> AuditActions:
    """Kinds of entries this team has, for a filter."""
    return AuditActions(actions=service.known_actions(db, team_id, user))


@router.get("/verification", response_model=AuditVerification)
def verify_audit_log(team_id: UUID, db: DbSession, user: CurrentUser) -> AuditVerification:
    return service.verify(db, team_id, user)


@router.get("/export", response_class=Response)
def export_audit_log(
    team_id: UUID,
    db: DbSession,
    user: CurrentUser,
    filters: Filters,
    format: Literal["csv", "jsonl"] = "csv",
) -> Response:
    lines = service.export(db, team_id, user, filters, as_csv=format == "csv")
    kind = "text/csv; charset=utf-8" if format == "csv" else "application/x-ndjson"
    return Response(
        "".join(lines),
        media_type=kind,
        headers={"Content-Disposition": f'attachment; filename="audit-log.{format}"'},
    )
