"""What staff did, in a log of its own. What touches a team is also in the team's own log, with
the same reason, so customers see it without asking."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core import audit
from app.models import StaffAuditLog, StaffUser


def _payload(entry: StaffAuditLog) -> dict[str, Any]:
    return {
        "staff_id": str(entry.staff_id) if entry.staff_id else None,
        "action": entry.action,
        "target_type": entry.target_type,
        "target_id": entry.target_id,
        "team_id": str(entry.team_id) if entry.team_id else None,
        "reason": entry.reason,
        "details": entry.details or {},
    }


def record(
    db: Session,
    staff: StaffUser | None,
    action: str,
    target_type: str,
    target_id: object | None = None,
    *,
    team_id: uuid.UUID | None = None,
    reason: str | None = None,
    details: dict[str, Any] | None = None,
    ip: str | None = None,
    tell_team: bool = True,
) -> None:
    """Part of the caller's transaction, like the change it describes."""
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext('audit:staff'))"))
    before = db.scalar(
        select(StaffAuditLog.entry_hash)
        .order_by(StaffAuditLog.created_at.desc(), StaffAuditLog.id.desc())
        .limit(1)
    )
    entry = StaffAuditLog(
        staff_id=staff.id if staff else None,
        action=action,
        target_type=target_type,
        target_id=str(target_id) if target_id is not None else None,
        team_id=team_id,
        reason=reason,
        details=details or {},
        ip=ip,
        prev_hash=before,
        created_at=datetime.now(UTC),
    )
    entry.entry_hash = audit.entry_hash_of(before, _payload(entry))
    db.add(entry)
    db.flush()
    if team_id is not None and tell_team:
        audit.record(
            db,
            team_id=team_id,
            action=f"STAFF_{action}"[:48],
            target_type=target_type,
            target_id=target_id,
            details={"by": "CloudPilot staff", "reason": reason, **(details or {})},
        )


def first_changed(db: Session) -> uuid.UUID | None:
    """The first entry that is not as it was written, or that follows a removed one."""
    before: str | None = None
    rows = db.scalars(
        select(StaffAuditLog)
        .order_by(StaffAuditLog.created_at, StaffAuditLog.id)
        .execution_options(yield_per=1000)
    )
    try:
        for row in rows:
            if row.prev_hash != before or row.entry_hash != audit.entry_hash_of(
                before, _payload(row)
            ):
                return row.id
            before = row.entry_hash
    finally:
        rows.close()
    return None
