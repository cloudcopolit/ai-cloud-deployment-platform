"""What one person of the staff cannot do alone: somebody asks, and a second person agrees or
refuses (ADR-057)."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from app.core.errors import Conflict, Forbidden, NotFound
from app.models import StaffChange, StaffUser
from app.ops.permissions import ROLES, StaffPermission, require
from app.ops.record import record
from app.ops.schemas import ChangeRead, Outcome

WAITS = timedelta(days=7)
Payload = dict[str, Any]


@dataclass(frozen=True)
class Kind:
    needs: StaffPermission  # who may ask is also who may agree to somebody else's
    text: Callable[[Session, Payload], str]
    # done in the transaction that notes the second person's yes
    do: Callable[[Session, StaffUser, StaffChange], None]
    refused: Callable[[Session, Payload], None] | None = None


KINDS: dict[str, Kind] = {}  # filled by the modules that own them


def _now() -> datetime:
    return datetime.now(UTC)


def ask(db: Session, staff: StaffUser, kind: str, payload: Payload, reason: str) -> Outcome:
    require(staff, KINDS[kind].needs)
    waiting = db.scalar(
        select(StaffChange.id).where(
            StaffChange.kind == kind,
            StaffChange.payload == payload,
            StaffChange.status == "WAITING",
            StaffChange.expires_at > _now(),
        )
    )
    if waiting is not None:
        raise Conflict("Somebody asked for this already; it waits for a second person.")
    change = StaffChange(
        id=uuid.uuid4(),
        kind=kind,
        payload=payload,
        reason=reason,
        asked_by=staff.id,
        expires_at=_now() + WAITS,
    )
    db.add(change)
    db.flush()
    record(db, staff, "CHANGE_ASKED", "change", change.id, reason=reason, details={"kind": kind})
    db.commit()
    return Outcome(done=False, change_id=change.id)


def list_changes(db: Session, staff: StaffUser) -> list[ChangeRead]:
    asked, decided = aliased(StaffUser), aliased(StaffUser)
    rows = db.execute(
        select(StaffChange, asked, decided)
        .join(asked, asked.id == StaffChange.asked_by)
        .outerjoin(decided, decided.id == StaffChange.decided_by)
        .order_by(StaffChange.created_at.desc())
        .limit(50)
    ).all()
    found = []
    for change, by, second in rows:
        late = change.status == "WAITING" and change.expires_at <= _now()
        status = "EXPIRED" if late else change.status
        allowed = KINDS[change.kind].needs in ROLES[staff.role] and by.id != staff.id
        found.append(
            ChangeRead(
                id=change.id,
                kind=change.kind,
                text=KINDS[change.kind].text(db, change.payload),
                reason=change.reason,
                status=status,
                asked_by=by.github_login,
                decided_by=second.github_login if second else None,
                created_at=change.created_at,
                expires_at=change.expires_at,
                may_decide=status == "WAITING" and allowed,
            )
        )
    return found


def decide(db: Session, staff: StaffUser, change_id: uuid.UUID, agree: bool) -> None:
    change = db.scalar(select(StaffChange).where(StaffChange.id == change_id).with_for_update())
    if change is None:
        raise NotFound("Change not found.")
    kind = KINDS[change.kind]
    require(staff, kind.needs)
    if change.asked_by == staff.id:
        raise Forbidden("You asked for this. A second person has to agree.")
    if change.status != "WAITING" or change.expires_at <= _now():
        raise Conflict("This change does not wait for a decision any more.")
    change.status = "DONE" if agree else "REFUSED"
    change.decided_by, change.decided_at = staff.id, _now()
    record(
        db,
        staff,
        "CHANGE_AGREED" if agree else "CHANGE_REFUSED",
        "change",
        change.id,
        reason=change.reason,
        details={"kind": change.kind},
    )
    if agree:
        kind.do(db, staff, change)
    elif kind.refused is not None:
        kind.refused(db, change.payload)
    db.commit()
