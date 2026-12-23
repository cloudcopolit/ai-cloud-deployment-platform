"""What staff tell all customers about CloudPilot itself: on the status page and, as long as it
goes on, on top of every page."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import BadRequest, Conflict, NotFound
from app.models import Announcement, StaffUser
from app.modules.status.service import PARTS
from app.ops.permissions import require
from app.ops.record import record
from app.ops.schemas import (
    AnnouncementList,
    AnnouncementMake,
    AnnouncementRow,
    AnnouncementSay,
    PartName,
)


def _now() -> datetime:
    return datetime.now(UTC)


def _row(db: Session, id_: uuid.UUID) -> Announcement:
    row = db.get(Announcement, id_, with_for_update=True)
    if row is None:
        raise NotFound("Announcement not found.")
    return row


def list_all(db: Session, staff: StaffUser) -> AnnouncementList:
    require(staff, "platform")
    rows = db.scalars(select(Announcement).order_by(Announcement.starts_at.desc()).limit(50))
    return AnnouncementList(
        parts=[PartName(key=part[0], name=part[1]) for part in PARTS],
        rows=[AnnouncementRow.model_validate(row) for row in rows],
    )


def make(db: Session, staff: StaffUser, data: AnnouncementMake) -> None:
    """An incident begins now and has no end yet; maintenance has both."""
    require(staff, "switches")
    known = {part[0] for part in PARTS}
    if unknown := set(data.parts) - known:
        raise BadRequest(f"There is no such part: {', '.join(sorted(unknown))}.")
    starts_at = data.starts_at or _now()
    if data.kind == "MAINTENANCE":
        if data.ends_at is None or data.ends_at <= starts_at:
            raise BadRequest("Say when the maintenance begins and when it ends.")
    elif data.ends_at is not None:
        raise BadRequest("Nobody knows yet when an incident ends. Close it when it is over.")
    row = Announcement(
        id=uuid.uuid4(),
        kind=data.kind,
        title=data.title,
        parts=data.parts,
        said=[{"at": _now().isoformat(), "text": data.text}],
        starts_at=starts_at,
        ends_at=data.ends_at,
        made_by=staff.id,
        created_at=_now(),
    )
    db.add(row)
    db.flush()
    details = {"title": data.title, "kind": data.kind}
    record(db, staff, "ANNOUNCED", "announcement", row.id, details=details)
    db.commit()


def say(db: Session, staff: StaffUser, id_: uuid.UUID, data: AnnouncementSay) -> None:
    """One more thing about it, and whether it is over."""
    require(staff, "switches")
    row = _row(db, id_)
    if row.ends_at is not None and row.ends_at <= _now():
        raise Conflict("This is over. Make a new announcement.")
    row.said = [*row.said, {"at": _now().isoformat(), "text": data.text}]
    if data.over:
        row.starts_at = min(row.starts_at, _now())  # maintenance that did not take place
        row.ends_at = _now()
    record(
        db,
        staff,
        "ANNOUNCEMENT_ENDED" if data.over else "ANNOUNCEMENT_CONTINUED",
        "announcement",
        row.id,
        details={"title": row.title},
    )
    db.commit()
