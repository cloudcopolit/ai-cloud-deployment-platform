"""What a team's plan allows."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import QuotaExceeded
from app.models import Plan, Subscription


def plan_of(db: Session, team_id: UUID) -> Plan | None:
    return db.scalar(
        select(Plan)
        .join(Subscription, Subscription.plan_id == Plan.id)
        .where(Subscription.team_id == team_id, Subscription.status.in_(["ACTIVE", "TRIALING"]))
        .limit(1)
    )


def check_limit(db: Session, team_id: UUID, limit: str, current: int, noun: str) -> None:
    """Room for one more, or an answer that names the limit."""
    plan = plan_of(db, team_id)
    most = (plan.limits or {}).get(limit) if plan else None
    if plan is not None and most is not None and current >= most:
        raise QuotaExceeded(
            f"Plan limit: max {most} {noun} on {plan.name} plan.",
            details={"limit": most, "current": current},
        )
