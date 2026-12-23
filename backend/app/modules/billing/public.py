"""What CloudPilot costs, for somebody who has no account yet. The estimate is counted by the same
code as an invoice."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Plan
from app.modules.billing import catalog
from app.modules.billing.prices import ZERO, Prices, Use, cents, month_lines, share_of
from app.modules.billing.schemas import (
    LineRead,
    PlanEstimate,
    PlanLimits,
    PricesRead,
    PublicPlan,
    PublicPlans,
    Usage,
)

# a month like any other; parts of a month do not matter here
_DAYS = [date(2027, 1, 1) + timedelta(days=n) for n in range(30)]


def limits_of(plan: Plan) -> PlanLimits:
    return PlanLimits.model_validate(
        {key: plan.limits[key] for key in PlanLimits.model_fields if key in plan.limits}
    )


def plans(db: Session) -> PublicPlans:
    return PublicPlans(
        enabled=settings.billing_enabled,
        plans=[
            PublicPlan(
                code=plan.code,
                name=plan.name,
                currency=version.currency,
                prices=PricesRead.of(catalog.prices_of(version)),
                limits=limits_of(plan),
            )
            for plan, version in catalog.live_versions(db)
        ],
    )


def _uses(usage: Usage) -> tuple[list[Use], dict[uuid.UUID, str]]:
    """Every day the same; the costs of AWS spread evenly."""
    count = usage.projects * usage.environments
    a_day = usage.aws_usd / count / len(_DAYS)
    names: dict[uuid.UUID, str] = {}
    uses: list[Use] = []
    for project in range(usage.projects):
        project_id = uuid.UUID(int=project + 1)
        names[project_id] = str(project + 1)
        for environment in range(usage.environments):
            id_ = uuid.UUID(int=(project + 1) * 1000 + environment)
            label = f"{project + 1} / {environment + 1}"
            uses += [
                Use(day, "ENVIRONMENT", label, a_day, project_id, id_, basis="plan")
                for day in _DAYS
            ]
    for server in range(usage.servers):
        id_ = uuid.UUID(int=server + 1)
        uses += [Use(day, "SERVER", str(server + 1), Decimal(1), server_id=id_) for day in _DAYS]
    return uses, names


_TOGETHER = {
    "PROJECT": "Projects",
    "PLACES": "Projects up to the number the plan starts with",
    "ENVIRONMENT": "Environments beyond those of the plan",
    "AWS_SHARE": "Share of what AWS costs",
    "SERVER": "Your own servers",
}


def _share(prices: Prices, usage: Usage) -> Decimal:
    """An invoice rounds the share of each environment to a cent. Of many small ones nobody wants
    to see that in an estimate."""
    share = share_of(usage.aws_usd, prices.aws_share) * prices.usd_rate
    limit = prices.aws_share_limit
    count = usage.projects * usage.environments
    return cents(share if limit is None else min(share, limit * count))


def estimate(db: Session, usage: Usage) -> list[PlanEstimate]:
    uses, names = _uses(usage)
    found = []
    for plan, version in catalog.live_versions(db):
        prices = catalog.prices_of(version)
        lines = month_lines(
            prices,
            version.currency,
            uses,
            days=_DAYS,
            length=len(_DAYS),
            projects=names,
        )
        by_kind: dict[str, Decimal] = {}
        for line in lines:
            by_kind[line.kind] = by_kind.get(line.kind, ZERO) + line.amount
        if "AWS_SHARE" in by_kind:
            by_kind["AWS_SHARE"] = _share(prices, usage)
        limits = limits_of(plan)
        found.append(
            PlanEstimate(
                code=plan.code,
                name=plan.name,
                currency=version.currency,
                lines=[
                    LineRead(kind=kind, text=_TOGETHER[kind], how="", amount=amount)
                    for kind, amount in by_kind.items()
                ],
                total=sum(by_kind.values(), ZERO),
                fits=(limits.max_projects is None or usage.projects <= limits.max_projects)
                and (
                    limits.max_environments is None or usage.environments <= limits.max_environments
                ),
            )
        )
    return found
