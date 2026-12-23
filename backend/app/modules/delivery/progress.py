"""Moving a delivery along. The worker and the deploy runner share these, each for the steps it
is responsible for."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.switches import is_on, is_paused
from app.models import Delivery, Environment, Project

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


def is_held(db: Session, delivery: Delivery) -> bool:
    """Whether staff stopped it: for good when the team is paused, until later when automatic
    delivery is turned off for a while. Somebody's own request is not automatic."""
    team_id = db.scalar(
        select(Project.team_id)
        .join(Environment, Environment.project_id == Project.id)
        .where(Environment.id == delivery.environment_id)
    )
    if team_id is None:  # pragma: no cover - an environment has a project
        return False
    if is_paused(db, team_id):
        end(
            db,
            delivery,
            "BLOCKED",
            "New work of this team waits; every page says why.",
        )
        return True
    if delivery.requested_by is None and not is_on(db, "delivery", team_id):
        if is_too_old(delivery):
            end(db, delivery, "FAILED", "Automatic delivery was paused for too long.")
        else:
            again(db, delivery, 60, "Automatic delivery is paused for the moment.")
        return True
    return False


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
