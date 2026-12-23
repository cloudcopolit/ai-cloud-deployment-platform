"""What teams use, noted once a day, and what a month of it comes to. Rows are written for every
team, also while nobody pays: the numbers of today explain the invoice of next year."""

from __future__ import annotations

import uuid
from calendar import monthrange
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import settings
from app.deploy.live import live_deployments
from app.models import (
    AiCall,
    Environment,
    Plan,
    PriceVersion,
    Project,
    Server,
    Subscription,
    Team,
    UsageDay,
)
from app.modules.billing import catalog, clock, runs
from app.modules.billing.prices import Line, Prices, Use, month_lines
from app.modules.environments.service import stoppable
from app.modules.hours.clock import share_asleep
from app.modules.hours.schemas import stored as stored_hours

DAY = timedelta(days=1)


def month_of(day: date) -> tuple[date, date]:
    """The first and the last day of its month."""
    return day.replace(day=1), day.replace(day=monthrange(day.year, day.month)[1])


def days_between(first: date, last: date) -> list[date]:
    return [first + timedelta(days=n) for n in range((last - first).days + 1)]


def start_of(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, tzinfo=UTC)


# ───────────────────────── noting a day ─────────────────────────
def _write(db: Session, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    query = insert(UsageDay).values(rows)
    db.execute(
        query.on_conflict_do_update(
            constraint="uq_usage_days_subject",
            set_={
                "label": query.excluded.label,
                "quantity": query.excluded.quantity,
                "basis": query.excluded.basis,
            },
            # what AWS counted is better than what a plan said
            where=UsageDay.basis.is_distinct_from("aws"),
        )
    )


def _active_team() -> Any:
    """Not one that is closed, or that may not work because an invoice is open: it pays nothing
    for days on which it could not use CloudPilot."""
    return (Team.closed_at.is_(None), Team.unpaid_since.is_(None))


def _environments(db: Session, day: date) -> list[dict[str, Any]]:
    live = live_deployments()
    length = monthrange(day.year, day.month)[1]
    rows = db.execute(
        select(Environment, Project.team_id, Project.name, live.c.usd)
        .join(live, live.c.environment_id == Environment.id)
        .join(Project, Project.id == Environment.project_id)
        .join(Team, Team.id == Project.team_id)
        .where(
            Environment.archived_at.is_(None),
            *_active_team(),
        )
    ).all()
    found = []
    for environment, team_id, project, usd in rows:
        on_aws = environment.server_id is None
        monthly = Decimal(str(usd or 0)) if on_aws else Decimal(0)
        if on_aws and (rule := stored_hours(environment.hours)).on:
            asleep = stoppable(db, environment, with_database=rule.database)
            monthly -= Decimal(str(round(asleep * share_asleep(rule), 2)))
        found.append(
            {
                "id": uuid.uuid4(),
                "team_id": team_id,
                "day": day,
                # a copy for a pull request costs nothing at CloudPilot; its AWS bill counts for
                # the budget
                "kind": "COPY" if environment.preview_of_id else "ENVIRONMENT",
                "project_id": environment.project_id,
                "environment_id": environment.id,
                "server_id": None,
                "label": f"{project} / {environment.name}"[:300],
                "quantity": max(Decimal(0), monthly) / length,
                "basis": "plan" if on_aws else None,
            }
        )
    return found


def _servers(db: Session, day: date) -> list[dict[str, Any]]:
    rows = db.execute(
        select(Server.id, Server.team_id, Server.name)
        .join(Team, Team.id == Server.team_id)
        .where(Server.status.in_(["ACTIVE"]), *_active_team())
    )
    return [
        {
            "id": uuid.uuid4(),
            "team_id": team_id,
            "day": day,
            "kind": "SERVER",
            "project_id": None,
            "environment_id": None,
            "server_id": id_,
            "label": name,
            "quantity": Decimal(1),
            "basis": None,
        }
        for id_, team_id, name in rows
    ]


def _runs(db: Session, day: date) -> list[dict[str, Any]]:
    """Analyses that asked a model for the first time on this day."""
    begun = func.min(AiCall.created_at)
    first_calls = (
        select(AiCall.team_id, AiCall.analysis_id, begun.label("at"))
        # an analysis ends long before a day is over
        .where(AiCall.analysis_id.is_not(None), AiCall.created_at >= start_of(day) - DAY)
        .group_by(AiCall.team_id, AiCall.analysis_id)
        .subquery()
    )
    rows = db.execute(
        select(first_calls.c.team_id, func.count())
        .where(first_calls.c.at >= start_of(day), first_calls.c.at < start_of(day) + DAY)
        .group_by(first_calls.c.team_id)
    )
    found = []
    for team_id, made in rows:
        if settings.billing_enabled:
            # two at the same moment can both find the last free place: the second is a present
            before = runs.noted(db, team_id, day.replace(day=1), day - DAY)
            made = min(made, max(0, runs.allowed(db, team_id) - before))
        found.append(
            {
                "id": uuid.uuid4(),
                "team_id": team_id,
                "day": day,
                "kind": "AI_RUNS",
                "project_id": None,
                "environment_id": None,
                "server_id": None,
                "label": "Analyses with AI",
                "quantity": Decimal(made),
                "basis": None,
            }
        )
    return found


def note(db: Session) -> None:
    """What every team uses today; the runs of yesterday's last hour as well. The caller commits."""
    today = clock.today()
    _write(db, _environments(db, today))
    _write(db, _servers(db, today))
    _write(db, _runs(db, today - DAY))
    _write(db, _runs(db, today))


# ───────────────────────── a month ─────────────────────────
@dataclass(frozen=True)
class Part:
    """Days of a month under one price list."""

    plan: Plan
    version: PriceVersion
    prices: Prices
    days: list[date]
    lines: list[Line]


def uses_between(db: Session, team_id: uuid.UUID, first: date, last: date) -> list[Use]:
    rows = db.scalars(
        select(UsageDay).where(UsageDay.team_id == team_id, UsageDay.day.between(first, last))
    )
    return [
        Use(
            day=row.day,
            kind=row.kind,
            label=row.label,
            quantity=row.quantity,
            project_id=row.project_id,
            environment_id=row.environment_id,
            server_id=row.server_id,
            basis=row.basis,
        )
        for row in rows
    ]


def _plans_by_day(
    db: Session, team_id: uuid.UUID, days: Iterable[date]
) -> list[tuple[Plan, PriceVersion, list[date]]]:
    """Which price list counts on which day: the one in force when the day ended, or now."""
    rows = db.execute(
        select(Subscription, Plan, PriceVersion)
        .join(Plan, Plan.id == Subscription.plan_id)
        .join(PriceVersion, PriceVersion.id == Subscription.price_version_id)
        .where(Subscription.team_id == team_id)
        .order_by(Subscription.started_at)
    ).all()
    found: dict[uuid.UUID, tuple[Plan, PriceVersion, list[date]]] = {}
    for day in days:
        end = start_of(day) + DAY
        in_force = [
            (plan, version)
            for row, plan, version in rows
            if row.started_at < end and (row.ended_at is None or row.ended_at >= end)
        ]
        if in_force:
            plan, version = in_force[-1]
            found.setdefault(version.id, (plan, version, []))[2].append(day)
    return list(found.values())


def month(db: Session, team_id: uuid.UUID, first: date, last: date) -> list[Part]:
    """What the days from first to last, all in one month, come to."""
    uses = uses_between(db, team_id, first, last)
    names = dict(
        db.execute(select(Project.id, Project.name).where(Project.team_id == team_id)).all()
    )
    given = runs.from_staff(db, team_id)
    found = []
    for plan, version, days in _plans_by_day(db, team_id, days_between(first, last)):
        prices = catalog.prices_of(version)
        lines = month_lines(
            prices,
            version.currency,
            uses,
            days=days,
            length=monthrange(first.year, first.month)[1],
            projects=names,
            runs_free=given,
        )
        found.append(Part(plan, version, prices, days, lines))
    return found
