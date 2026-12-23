"""What a team's plan allows."""

from datetime import UTC, datetime
from uuid import UUID

from cloudpilot_ai.words import counted
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import QuotaExceeded
from app.models import LimitOverride, Plan, Subscription


def plan_of(db: Session, team_id: UUID) -> Plan | None:
    return db.scalar(
        select(Plan)
        .join(Subscription, Subscription.plan_id == Plan.id)
        .where(Subscription.team_id == team_id, Subscription.status.in_(["ACTIVE", "TRIALING"]))
        .limit(1)
    )


def override_of(db: Session, team_id: UUID, limit: str) -> int | None:
    """Another limit that staff gave this team for a while."""
    return db.scalar(
        select(LimitOverride.value).where(
            LimitOverride.team_id == team_id,
            LimitOverride.limit_key == limit,
            LimitOverride.ended_at.is_(None),
            LimitOverride.until > datetime.now(UTC),
        )
    )


def check_limit(db: Session, team_id: UUID, limit: str, current: int, noun: str) -> None:
    """Room for one more, or an answer that names the limit."""
    plan = plan_of(db, team_id)
    most = (plan.limits or {}).get(limit) if plan else None
    if plan is None or most is None:
        return
    own = override_of(db, team_id, limit)
    most = most if own is None else own
    if current >= most:
        raise QuotaExceeded(
            f"The plan {plan.name} holds {counted(most, noun)}, and there is no room for one more.",
            details={"limit": most, "current": current},
        )
