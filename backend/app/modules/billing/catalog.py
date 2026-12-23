"""The plans, their prices, and which of them a team has."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import Plan, PriceVersion, Subscription
from app.modules.billing import clock
from app.modules.billing.prices import Prices, Step

IN_FORCE = ("ACTIVE", "TRIALING")
_STEPS = [
    Step(up_to_usd=Decimal(1000), percent=Decimal(10)),
    Step(up_to_usd=Decimal(10_000), percent=Decimal(7)),
    Step(up_to_usd=None, percent=Decimal(5)),
]
_PRO = Prices(
    project=Decimal(29),
    environments_included=2,
    environment=Decimal(10),
    server=Decimal(15),
    aws_share=_STEPS,
    aws_share_limit=Decimal(300),
    ai_runs_included=20,
    ai_run=Decimal("0.50"),
)
# What a new installation starts with. Later prices are made in the console, by two people.
FIRST: dict[str, tuple[str, dict[str, Any], Prices]] = {
    "FREE": (
        "Free",
        {"max_projects": 1, "max_environments": 1, "production": False},
        Prices(
            project=Decimal(0),
            environments_included=1,
            environment=Decimal(0),
            server=Decimal(0),
            ai_runs_included=5,
            ai_run=Decimal(0),
        ),
    ),
    "PRO": ("Pro", {}, _PRO),
    "AGENCY": (
        "Agency",
        {},
        _PRO.model_copy(update={"project": Decimal(19), "projects_at_least": 10}),
    ),
}


def seed_plans(db: Session) -> dict[str, Plan]:
    """The plans and their first prices, where they are missing. The caller commits."""
    found: dict[str, Plan] = {}
    for code, (name, limits, prices) in FIRST.items():
        plan = db.scalar(select(Plan).where(Plan.code == code))
        if plan is None:
            plan = Plan(id=uuid.uuid4(), code=code, name=name, limits=limits)
            plan.monthly_price = prices.project
            db.add(plan)
            db.flush()
        found[code] = plan
        version = db.scalar(select(PriceVersion).where(PriceVersion.plan_id == plan.id).limit(1))
        if version is None:
            version = PriceVersion(
                id=uuid.uuid4(),
                plan_id=plan.id,
                number=1,
                prices=prices.model_dump(mode="json"),
                status="LIVE",
                note="The first prices.",
                published_at=clock.now(),
            )
            db.add(version)
            db.flush()
        db.execute(  # plans from before prices had versions
            update(Subscription)
            .where(Subscription.plan_id == plan.id, Subscription.price_version_id.is_(None))
            .values(price_version_id=version.id)
        )
    return found


def prices_of(version: PriceVersion) -> Prices:
    return Prices.model_validate(version.prices)


def live_versions(db: Session) -> list[tuple[Plan, PriceVersion]]:
    rows = db.execute(
        select(Plan, PriceVersion)
        .join(PriceVersion, PriceVersion.plan_id == Plan.id)
        .where(Plan.is_active, PriceVersion.status == "LIVE")
    ).all()
    order = {code: at for at, code in enumerate(FIRST)}
    found = [(plan, version) for plan, version in rows]
    return sorted(found, key=lambda one: (order.get(one[0].code, 99), one[1].currency))


def subscription_of(db: Session, team_id: uuid.UUID) -> tuple[Subscription, Plan] | None:
    row = db.execute(
        select(Subscription, Plan)
        .join(Plan, Plan.id == Subscription.plan_id)
        .where(Subscription.team_id == team_id, Subscription.status.in_(IN_FORCE))
        .limit(1)
    ).one_or_none()
    return (row[0], row[1]) if row else None


def begin(db: Session, team_id: uuid.UUID, plan: Plan, version: PriceVersion | None) -> None:
    """From now on the team has this plan; the one before ends. The caller commits."""
    now = clock.now()
    if (before := subscription_of(db, team_id)) is not None:
        before[0].status, before[0].ended_at = "CANCELLED", now
        db.flush()
    db.add(
        Subscription(
            id=uuid.uuid4(),
            team_id=team_id,
            plan_id=plan.id,
            price_version_id=version.id if version else None,
            status="ACTIVE",
            price_at_subscription=prices_of(version).project if version else plan.monthly_price,
            started_at=now,
            current_period_start=now,
        )
    )
    db.flush()


def begin_free(db: Session, team_id: uuid.UUID) -> None:
    """Every team starts with this."""
    plan = db.scalar(select(Plan).where(Plan.code == "FREE"))
    if plan is not None:
        version = db.scalar(
            select(PriceVersion).where(
                PriceVersion.plan_id == plan.id, PriceVersion.status == "LIVE"
            )
        )
        begin(db, team_id, plan, version)
