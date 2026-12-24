"""What a team's plan allows. A limit stops something new; what exists goes on as it is, also after
the plan changed (ADR-071)."""

from datetime import UTC, datetime
from uuid import UUID

from cloudpilot_ai.words import counted
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import QuotaExceeded
from app.models import Environment, LimitOverride, Plan, Subscription

# what staff can change for one team, for a while; "ai_runs" is app.modules.billing.runs'
OVERRIDES = ("max_projects", "max_environments", "ai_runs")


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
    """Room for one more, or an answer that names the limit. No limit while billing is off, because
    nobody could choose a plan with more."""
    if not settings.billing_enabled:
        return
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


def check_environment(db: Session, team_id: UUID, project_id: UUID, size: str) -> None:
    """One more environment of this size."""
    plan = plan_of(db, team_id) if settings.billing_enabled else None
    if plan is not None and size == "production" and plan.limits.get("production") is False:
        raise QuotaExceeded(
            f"The plan {plan.name} has no production environment. Make it a staging environment, "
            "or choose another plan.",
            details={"limit": "production"},
        )
    there = db.scalar(
        select(func.count()).where(
            Environment.project_id == project_id,
            Environment.archived_at.is_(None),
            Environment.preview_of_id.is_(None),
        )
    )
    check_limit(db, team_id, "max_environments", there or 0, "environment of a project")
