"""Sessions of people (ADR-065). The browser holds a random key, we hold its hash. A session ends
after an hour in which nobody did anything, after twelve hours in any case, and whenever somebody
ends it."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.one_time_secrets import SESSION, digest, new_secret
from app.models import User, UserSession

NOTE_USE_EVERY = timedelta(minutes=1)


def _now() -> datetime:
    return datetime.now(UTC)


def _is_ours(key: str | None) -> bool:
    return key is not None and key.startswith(f"{SESSION}_") and len(key) <= 100


def start(db: Session, user: User, previous: str | None = None) -> str:
    """The key of a new session. The one this browser had before ends with it."""
    end(db, previous)
    key, key_hash = new_secret(SESSION)
    expires = _now() + timedelta(hours=settings.session_hours)
    db.add(UserSession(user_id=user.id, key_hash=key_hash, expires_at=expires))
    db.commit()
    return key


def find(db: Session, key: str | None, *, active: bool = True) -> User | None:
    """Who a key belongs to. ``active``: a person did something, which keeps the session alive."""
    if key is None or not _is_ours(key):
        return None
    now = _now()
    row = db.execute(
        select(UserSession, User)
        .join(User, User.id == UserSession.user_id)
        .where(
            UserSession.key_hash == digest(key),
            UserSession.ended_at.is_(None),
            UserSession.expires_at > now,
            UserSession.used_at > now - timedelta(minutes=settings.session_idle_minutes),
            User.closed_at.is_(None),
        )
    ).one_or_none()
    if row is None:
        return None
    session, user = row
    if active and now - session.used_at > NOTE_USE_EVERY:
        session.used_at = now
        db.commit()
    return user


def end(db: Session, key: str | None) -> None:
    if key is not None and _is_ours(key):
        db.execute(
            update(UserSession)
            .where(UserSession.key_hash == digest(key), UserSession.ended_at.is_(None))
            .values(ended_at=_now())
        )
        db.commit()


def end_all(db: Session, user: User) -> None:
    """On every device. The caller commits."""
    db.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.ended_at.is_(None))
        .values(ended_at=_now())
    )
