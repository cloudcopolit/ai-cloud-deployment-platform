"""How CloudPilot itself is doing, for everybody (ADR-076). It says what the processes, the switches
of the staff and their announcements say; nobody writes "all is well" by hand."""

from __future__ import annotations

import threading
import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.switches import MEANINGS, Part
from app.models import Announcement, ProcessBeat, Switch
from app.modules.status.schemas import AnnouncementRead, PartRead, StatusRead

SILENT_AFTER = timedelta(minutes=4)
PAST = timedelta(days=90)
KEEP_S = 15.0

# key, name, the process that does it, the switch that turns it off
PARTS: tuple[tuple[str, str, str | None, Part | None], ...] = (
    ("site", "Website and API", None, None),
    ("analysis", "Analysis of repositories", "worker", "analysis"),
    ("deployments", "Plans and deployments", "runner", "deployments"),
    ("delivery", "Delivery on push", "worker", "delivery"),
    ("servers", "Connecting servers", None, "servers"),
    ("ai", "Assistant and AI", "worker", "ai"),
)
assert {part[3] for part in PARTS} - {None} == set(MEANINGS)  # noqa: S101 - none is forgotten


def _parts(db: Session, now: datetime) -> list[PartRead]:
    seen = {beat.service: beat.seen_at for beat in db.scalars(select(ProcessBeat))}
    switches = {switch.key: switch for switch in db.scalars(select(Switch))}
    found = []
    for key, name, process, switch_key in PARTS:
        switch = switches.get(switch_key) if switch_key else None
        if switch is not None and not switch.on:
            note = switch.note or (MEANINGS[switch_key].message if switch_key else None) or None
            found.append(PartRead(key=key, name=name, state="paused", note=note))
            continue
        silent = process is not None and (process not in seen or now - seen[process] > SILENT_AFTER)
        note = "It does not answer at the moment. What waits is done when it is back."
        found.append(
            PartRead(
                key=key,
                name=name,
                state="silent" if silent else "ok",
                note=note if silent else None,
            )
        )
    return found


def _read(db: Session) -> StatusRead:
    now = datetime.now(UTC)
    rows = [
        AnnouncementRead.model_validate(row)
        for row in db.scalars(
            select(Announcement)
            .where((Announcement.ends_at.is_(None)) | (Announcement.ends_at > now - PAST))
            .order_by(Announcement.starts_at.desc())
            .limit(100)
        )
    ]
    over = [row for row in rows if row.ends_at is not None and row.ends_at <= now]
    planned = [row for row in rows if row.starts_at > now]
    return StatusRead(
        at=now,
        parts=_parts(db, now),
        now=[row for row in rows if row not in over and row not in planned],
        planned=planned[::-1],
        past=[row for row in over if row not in planned],
    )


_kept: tuple[float, StatusRead] | None = None
_lock = threading.Lock()


def read(db: Session) -> StatusRead:
    """The same answer for everybody for some seconds: when something is broken, many ask."""
    global _kept
    with _lock:
        if _kept is None or _kept[0] < time.monotonic():
            _kept = (time.monotonic() + KEEP_S, _read(db))
        return _kept[1]


def forget() -> None:
    """For tests."""
    global _kept
    _kept = None
