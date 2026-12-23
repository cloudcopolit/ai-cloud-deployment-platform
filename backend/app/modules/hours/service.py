"""Working hours of an environment (ADR-070): the rule, and somebody who works late. Stopping and
starting is the deploy runner's work (app/deploy/power.py)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import Request
from sqlalchemy.orm import Session

from app.core import audit
from app.core.errors import BadRequest, Conflict
from app.models import Environment, Project, User
from app.modules.environments.lookup import environment_for, not_a_copy
from app.modules.environments.service import stoppable
from app.modules.hours import clock
from app.modules.hours.schemas import HoursRead, WorkingHours, stored


def now() -> datetime:
    return datetime.now(UTC)


def should_run(environment: Environment, at: datetime) -> bool:
    if environment.awake_until is not None and environment.awake_until > at:
        return True
    return clock.is_open(stored(environment.hours), at)


def _next_change(environment: Environment, at: datetime) -> datetime | None:
    rule = stored(environment.hours)
    late = environment.awake_until
    if late is not None and late > at and not clock.is_open(rule, late):
        return late
    return clock.next_change(rule, max(at, late) if late else at)


def read(
    db: Session, environment_id: uuid.UUID, user: User, like: WorkingHours | None = None
) -> HoursRead:
    """``like``: what it would be with another rule, for a form that is being filled in."""
    environment, _ = environment_for(db, environment_id, user)
    rule = like or stored(environment.hours)
    possible = environment.server_id is None and environment.preview_of_id is None
    saves = None
    if possible:
        whole = stoppable(db, environment, with_database=rule.database)
        saves = round(whole * clock.share_asleep(rule), 2)
    return HoursRead(
        rule=rule,
        possible=possible,
        power=environment.power,
        should_run=should_run(environment, now()),
        since=environment.power_since,
        error=environment.power_error,
        awake_until=environment.awake_until,
        next_change=_next_change(environment, now()),
        saves_usd=saves,
    )


def _on_aws(environment: Environment) -> None:
    not_a_copy(environment)
    if environment.server_id is not None:
        raise BadRequest(
            "Your own server costs the same whether the application runs or not, so CloudPilot "
            "does not stop it."
        )


def set_rule(
    db: Session,
    environment_id: uuid.UUID,
    user: User,
    rule: WorkingHours,
    request: Request | None = None,
) -> HoursRead:
    environment, project = environment_for(db, environment_id, user, "environments")
    _on_aws(environment)
    before = stored(environment.hours)
    changed = {n: v for n, v in rule.model_dump().items() if v != getattr(before, n)}
    environment.hours = rule.model_dump()
    environment.power_next_at = environment.power_error = None
    if not rule.on:
        environment.awake_until = None
    _note(db, project, environment, user, request, "WORKING_HOURS_CHANGED", {"changed": changed})
    db.commit()
    return read(db, environment_id, user)


def stay_awake(
    db: Session,
    environment_id: uuid.UUID,
    user: User,
    hours: int,
    request: Request | None = None,
) -> HoursRead:
    """For somebody who works late, or in the night of a release."""
    environment, project = environment_for(db, environment_id, user, "deploy")
    if not stored(environment.hours).on:
        raise Conflict("This environment runs all the time already.")
    environment.awake_until = now() + timedelta(hours=hours)
    environment.power_next_at = environment.power_error = None
    _note(db, project, environment, user, request, "KEPT_AWAKE", {"hours": hours})
    db.commit()
    return read(db, environment_id, user)


def back_to_the_rule(
    db: Session, environment_id: uuid.UUID, user: User, request: Request | None = None
) -> HoursRead:
    environment, project = environment_for(db, environment_id, user, "deploy")
    if environment.awake_until is not None:
        environment.awake_until = environment.power_next_at = None
        _note(db, project, environment, user, request, "KEPT_AWAKE", {"hours": 0})
        db.commit()
    return read(db, environment_id, user)


def _note(
    db: Session,
    project: Project,
    environment: Environment,
    user: User,
    request: Request | None,
    action: str,
    details: dict[str, object],
) -> None:
    audit.record(
        db,
        team_id=project.team_id,
        action=action,
        target_type="environment",
        target_id=environment.id,
        actor_user_id=user.id,
        request=audit.request_info(request),
        details={"environment": environment.name, **details},
    )
