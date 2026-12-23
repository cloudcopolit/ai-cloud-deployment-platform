"""Runs with AI: how many a team made, how many its plan holds, and whether one more may ask a
model. One analysis is one run, however many questions it asks."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import (
    AiCall,
    BillingAccount,
    LimitOverride,
    PriceVersion,
    Subscription,
    UsageDay,
)
from app.modules.billing import catalog, clock
from app.modules.billing.prices import runs_included


def _first_of_month() -> date:
    return clock.today().replace(day=1)


def noted(db: Session, team_id: uuid.UUID, first: date, last: date) -> int:
    return int(
        db.scalar(
            select(func.coalesce(func.sum(UsageDay.quantity), 0)).where(
                UsageDay.team_id == team_id,
                UsageDay.kind == "AI_RUNS",
                UsageDay.day.between(first, last),
            )
        )
        or 0
    )


def this_month(db: Session, team_id: uuid.UUID) -> int:
    return (
        db.scalar(
            select(func.count(AiCall.analysis_id.distinct())).where(
                AiCall.team_id == team_id,
                AiCall.analysis_id.is_not(None),
                AiCall.created_at >= datetime.combine(_first_of_month(), datetime.min.time(), UTC),
            )
        )
        or 0
    )


def _projects_this_month(db: Session, team_id: uuid.UUID) -> int:
    by_day = (
        select(func.count(UsageDay.project_id.distinct()).label("n"))
        .where(
            UsageDay.team_id == team_id,
            UsageDay.kind == "ENVIRONMENT",
            UsageDay.day >= _first_of_month(),
        )
        .group_by(UsageDay.day)
        .subquery()
    )
    return db.scalar(select(func.coalesce(func.max(by_day.c.n), 0))) or 0


def from_staff(db: Session, team_id: uuid.UUID) -> int | None:
    """Another number of runs than the plan's, given for a while."""
    return db.scalar(
        select(LimitOverride.value).where(
            LimitOverride.team_id == team_id,
            LimitOverride.limit_key == "ai_runs",
            LimitOverride.ended_at.is_(None),
            LimitOverride.until > clock.now(),
        )
    )


def free(db: Session, team_id: uuid.UUID) -> int | None:
    """How many runs a month are in the price now; None: no plan says anything."""
    given = from_staff(db, team_id)
    return of_the_plan(db, team_id) if given is None else given


def of_the_plan(db: Session, team_id: uuid.UUID) -> int | None:
    version = db.scalar(
        select(PriceVersion)
        .join(Subscription, Subscription.price_version_id == PriceVersion.id)
        .where(Subscription.team_id == team_id, Subscription.status.in_(catalog.IN_FORCE))
    )
    if version is None:
        return None
    return runs_included(catalog.prices_of(version), _projects_this_month(db, team_id))


def allowed(db: Session, team_id: uuid.UUID) -> int:
    """The free ones and those the team agreed to pay for."""
    in_price = free(db, team_id)
    if in_price is None:
        return 1_000_000
    account = db.get(BillingAccount, team_id)
    return in_price + (account.extra_ai_runs if account else 0)


def may_use_ai(db: Session, team_id: uuid.UUID | None) -> bool:
    """Whether one more analysis of the team may ask a model. Without one it goes on with rules
    alone, so the end of the runs never stops anybody's work."""
    if not settings.billing_enabled or team_id is None:
        return True
    return this_month(db, team_id) < allowed(db, team_id)
