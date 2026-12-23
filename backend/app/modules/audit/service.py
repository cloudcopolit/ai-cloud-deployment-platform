"""Reading a team's audit log: filters, export, and the proof that nobody changed it."""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import Select, select, tuple_
from sqlalchemy.orm import Session

from app.core import audit
from app.core.errors import BadRequest
from app.core.permissions import require
from app.models import AuditLog, User
from app.modules.audit.schemas import AuditPage, AuditVerification, TeamAuditEntry

MOST_IN_AN_EXPORT = 50_000


@dataclass(frozen=True)
class Filters:
    actor_id: UUID | None = None
    action: str | None = None
    target_id: str | None = None
    since: datetime | None = None
    until: datetime | None = None


def _query(team_id: UUID, filters: Filters) -> Select[AuditLog, User]:
    query = (
        select(AuditLog, User)
        .outerjoin(User, User.id == AuditLog.actor_user_id)
        .where(AuditLog.team_id == team_id)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
    )
    if filters.actor_id is not None:
        query = query.where(AuditLog.actor_user_id == filters.actor_id)
    if filters.action:
        query = query.where(AuditLog.action == filters.action)
    if filters.target_id:
        query = query.where(AuditLog.target_id == filters.target_id)
    if filters.since is not None:
        query = query.where(AuditLog.created_at >= filters.since)
    if filters.until is not None:
        query = query.where(AuditLog.created_at < filters.until)
    return query


def _names_of_targets(db: Session, rows: Sequence[AuditLog]) -> dict[str, str]:
    """The log keeps ids of people, not their names: a name can change or have to be forgotten."""
    ids = {UUID(row.target_id) for row in rows if row.target_type == "user" and row.target_id}
    if not ids:
        return {}
    people = db.scalars(select(User).where(User.id.in_(ids)))
    return {str(person.id): person.name or person.email or "" for person in people}


def _read(row: AuditLog, actor: User | None, targets: dict[str, str]) -> TeamAuditEntry:
    return TeamAuditEntry(
        id=row.id,
        created_at=row.created_at,
        action=row.action,
        actor_user_id=row.actor_user_id,
        actor_name=(actor.name or actor.email) if actor else None,
        actor_token=row.actor_token,
        target_type=row.target_type,
        target_id=row.target_id,
        target_name=targets.get(row.target_id or "") or None,
        plan_hash=row.plan_hash,
        ip=row.ip,
        details=row.details or {},
        entry_hash=row.entry_hash,
    )


def _position(before: str) -> tuple[datetime, UUID]:
    try:
        at, _, id_ = before.partition("_")
        return datetime.fromisoformat(at), UUID(id_)
    except ValueError:
        raise BadRequest("This page of the log does not exist.") from None


def read_page(
    db: Session, team_id: UUID, user: User, filters: Filters, *, before: str | None, limit: int
) -> AuditPage:
    require(db, user, team_id, "audit")
    query = _query(team_id, filters)
    if before:
        query = query.where(tuple_(AuditLog.created_at, AuditLog.id) < _position(before))
    rows = db.execute(query.limit(limit + 1)).all()
    targets = _names_of_targets(db, [row for row, _ in rows[:limit]])
    shown = [_read(row, actor, targets) for row, actor in rows[:limit]]
    last = shown[-1] if len(rows) > limit else None
    return AuditPage(
        entries=shown,
        next=f"{last.created_at.isoformat()}_{last.id}" if last else None,
    )


def known_actions(db: Session, team_id: UUID, user: User) -> list[str]:
    require(db, user, team_id, "audit")
    query = select(AuditLog.action).where(AuditLog.team_id == team_id).distinct()
    return sorted(db.scalars(query))


def verify(db: Session, team_id: UUID, user: User) -> AuditVerification:
    require(db, user, team_id, "audit")
    entries, broken = audit.check_chain(db, team_id)
    return AuditVerification(
        intact=broken is None,
        entries=entries,
        broken_entry_id=broken,
        checked_at=datetime.now(UTC),
    )


# ───────────────────────── export ─────────────────────────
def _cell(value: object) -> str:
    """A spreadsheet runs a cell that starts like a formula; details hold what people typed."""
    text = "" if value is None else str(value)
    return f"'{text}" if text[:1] in {"=", "+", "-", "@", "\t", "\r"} else text


def _as_csv(entries: Iterator[TeamAuditEntry]) -> Iterator[str]:
    names = [name for name in TeamAuditEntry.model_fields if name != "details"]
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([*names, "details"])
    for entry in entries:
        writer.writerow(
            [_cell(getattr(entry, name)) for name in names]
            + [_cell(json.dumps(entry.details, sort_keys=True, default=str))]
        )
        yield buffer.getvalue()
        buffer.seek(0)
        buffer.truncate()
    yield buffer.getvalue()  # the header alone, when there is nothing else


def _as_json_lines(entries: Iterator[TeamAuditEntry]) -> Iterator[str]:
    for entry in entries:
        yield entry.model_dump_json() + "\n"


def export(db: Session, team_id: UUID, user: User, filters: Filters, *, as_csv: bool) -> list[str]:
    require(db, user, team_id, "audit")
    rows = db.execute(_query(team_id, filters).limit(MOST_IN_AN_EXPORT)).all()
    targets = _names_of_targets(db, [row for row, _ in rows])
    entries = (_read(row, actor, targets) for row, actor in rows)
    # built before the answer starts: the connection belongs to the request, not to its reader
    return list(_as_csv(entries) if as_csv else _as_json_lines(entries))
