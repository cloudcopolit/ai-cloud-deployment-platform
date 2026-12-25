"""Sign-in of staff: GitHub says who somebody is, our own list says whether they are staff, and the
session is kept here, so that removing somebody ends it with their next click."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.dependencies import DbSession
from app.core.errors import Unauthorized
from app.core.one_time_secrets import digest, new_secret
from app.core.security import BACKGROUND_HEADER
from app.models import StaffSession, StaffUser
from app.ops.github_org import Person, Refused
from app.ops.record import record
from app.ops.settings import ops_settings

COOKIE = "ops_session"


def _now() -> datetime:
    return datetime.now(UTC)


def sign_in(db: Session, person: Person, ip: str | None) -> str:
    """The key of a new session."""
    staff = db.scalar(
        select(StaffUser).where(
            (StaffUser.github_user_id == person.github_id)
            | (StaffUser.github_user_id.is_(None) & (StaffUser.github_login == person.login))
        )
    )
    if staff is None or staff.removed_at is not None:
        raise Refused("not_staff")
    staff.github_user_id, staff.name = person.github_id, person.name
    staff.signed_in_at = _now()
    key, key_hash = new_secret("cpo")
    db.add(
        StaffSession(
            staff_id=staff.id,
            key_hash=key_hash,
            ip=ip,
            expires_at=_now() + timedelta(hours=ops_settings.session_hours),
        )
    )
    record(db, staff, "SIGNED_IN", "staff", staff.id, ip=ip)
    db.commit()
    return key


def _find(db: Session, request: Request) -> tuple[StaffSession, StaffUser] | None:
    key = request.cookies.get(COOKIE)
    if not key or len(key) > 100:
        return None
    idle_since = _now() - timedelta(minutes=ops_settings.idle_minutes)
    row = db.execute(
        select(StaffSession, StaffUser)
        .join(StaffUser, StaffUser.id == StaffSession.staff_id)
        .where(
            StaffSession.key_hash == digest(key),
            StaffSession.ended_at.is_(None),
            StaffSession.expires_at > _now(),
            StaffSession.used_at > idle_since,
            StaffUser.removed_at.is_(None),
        )
    ).one_or_none()
    return (row[0], row[1]) if row else None


def sign_out(db: Session, request: Request) -> None:
    if found := _find(db, request):
        found[0].ended_at = _now()
        db.commit()


def end_sessions(db: Session, staff: StaffUser) -> None:
    """The caller commits."""
    db.execute(
        update(StaffSession)
        .where(StaffSession.staff_id == staff.id, StaffSession.ended_at.is_(None))
        .values(ended_at=_now())
    )


def current_staff(request: Request, db: DbSession) -> StaffUser:
    found = _find(db, request)
    if found is None:
        raise Unauthorized("Sign in to the console.")
    session, staff = found
    # a page that looks again by itself is not somebody who works
    if BACKGROUND_HEADER not in request.headers and _now() - session.used_at > timedelta(minutes=1):
        session.used_at = _now()
        db.commit()
    return staff


Staff = Annotated[StaffUser, Depends(current_staff)]
