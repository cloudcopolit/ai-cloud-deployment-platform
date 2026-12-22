"""Moving a delivery along. The worker and the deploy runner share these, each for the steps it
is responsible for."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Delivery

LEASE = timedelta(minutes=2)  # another process takes over when this one disappears
GIVE_UP_AFTER = timedelta(hours=2)


def now() -> datetime:
    return datetime.now(UTC)


def is_too_old(delivery: Delivery) -> bool:
    return now() - delivery.created_at > GIVE_UP_AFTER


def claim(db: Session, statuses: tuple[str, ...]) -> Delivery | None:
    """The delivery that waits longest for one of these steps. Nobody else gets it meanwhile."""
    found = db.scalar(
        select(Delivery)
        .where(Delivery.status.in_(statuses), Delivery.next_at <= now())
        .order_by(Delivery.next_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if found is not None:
        found.next_at = now() + LEASE
    db.commit()
    return found


def again(db: Session, delivery: Delivery, seconds: float, reason: str | None = None) -> None:
    """Look at it again later; ``reason`` is what it waits for."""
    delivery.next_at, delivery.reason = now() + timedelta(seconds=seconds), reason
    db.commit()


def move(db: Session, delivery: Delivery, status: str, reason: str | None = None) -> None:
    """On to the next step, unless a newer commit ended it meanwhile."""
    db.flush()
    db.refresh(delivery, ["status"], with_for_update=True)
    if delivery.status != "SUPERSEDED":
        delivery.status, delivery.reason, delivery.next_at = status, reason, now()
    db.commit()


def end(db: Session, delivery: Delivery, status: str, reason: str | None = None) -> None:
    db.flush()
    db.refresh(delivery, ["status"], with_for_update=True)
    if delivery.status != "SUPERSEDED":
        delivery.status, delivery.completed_at = status, now()
        delivery.reason = reason[:2000] if reason else None
    db.commit()
