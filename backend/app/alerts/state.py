"""Opens and closes alerts. Whoever finds something out (the check from outside, CloudWatch, an
agent) says what is wrong now; only a change becomes a row and a message."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from cloudpilot_ai.words import counted
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.alerts import kinds, tell
from app.alerts.kinds import Kind
from app.models import Alert, Environment

# something that comes and goes is told a few times and then only shown
FLAPS_IN, MOST_TOLD = timedelta(hours=1), 3


def _open(db: Session, environment_id: uuid.UUID, kind: str, subject: str) -> Alert | None:
    return db.scalar(
        select(Alert).where(
            Alert.environment_id == environment_id,
            Alert.kind == kind,
            Alert.subject == subject,
            Alert.status == "OPEN",
        )
    )


def _times_lately(db: Session, environment_id: uuid.UUID, kind: str, subject: str) -> int:
    count = select(func.count()).where(
        Alert.environment_id == environment_id,
        Alert.kind == kind,
        Alert.subject == subject,
        Alert.opened_at > datetime.now(UTC) - FLAPS_IN,
    )
    return db.scalar(count) or 0


def note(
    db: Session,
    environment: Environment,
    kind: Kind,
    subject: str,
    *,
    wrong: bool,
    detail: str = "",
) -> bool:
    """Whether something changed. The caller commits."""
    subject = subject[:64]
    # two messages about the same thing at the same moment open one alert
    lock = f"alert:{environment.id}:{kind}:{subject}"
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": lock})
    current = _open(db, environment.id, kind, subject)
    if wrong == (current is not None):
        return False
    lately = _times_lately(db, environment.id, kind, subject)
    if current is None:
        message = kinds.sentence(kind, subject, detail)
        db.add(Alert(environment_id=environment.id, kind=kind, subject=subject, message=message))
        db.flush()
        if lately < MOST_TOLD:
            last = lately == MOST_TOLD - 1
            more = " It comes and goes; for an hour this is the last message about it."
            tell.alert(db, environment, "ALERT_OPENED", message + (more if last else ""))
        return True
    _close(current)
    if lately <= MOST_TOLD:
        minutes = _minutes(current)
        tell.alert(db, environment, "ALERT_CLOSED", f"{kinds.over(kind, subject)} {minutes}")
    return True


def _close(alert: Alert) -> None:
    alert.status, alert.closed_at = "CLOSED", datetime.now(UTC)


def _minutes(alert: Alert) -> str:
    assert alert.closed_at is not None  # noqa: S101 - closed just before
    minutes = max(1, round((alert.closed_at - alert.opened_at).total_seconds() / 60))
    if minutes < 120:
        return f"It lasted {counted(minutes, 'minute')}."
    return f"It lasted {round(minutes / 60)} hours."


def close_all(db: Session, environment_id: uuid.UUID, only: tuple[Kind, ...] = kinds.KINDS) -> None:
    """Without a message: nobody watches this any more, or nothing runs. The caller commits."""
    open_ones = select(Alert).where(
        Alert.environment_id == environment_id, Alert.status == "OPEN", Alert.kind.in_(only)
    )
    for alert in db.scalars(open_ones):
        _close(alert)


def open_alerts(db: Session, environment_id: uuid.UUID) -> int:
    count = select(func.count()).where(
        Alert.environment_id == environment_id, Alert.status == "OPEN"
    )
    return db.scalar(count) or 0
