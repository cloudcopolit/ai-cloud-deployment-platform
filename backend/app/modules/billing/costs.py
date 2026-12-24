"""What AWS cost month by month, and for which project. From the days that are noted anyway."""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Client, Project, UsageDay
from app.modules.billing import clock
from app.modules.billing.prices import cents
from app.modules.billing.schemas import CostMonth, ProjectCost
from app.modules.billing.usage import month_of


def months_until_now(count: int) -> list[date]:
    """The first days of this month and of those before it, oldest first."""
    first, _ = month_of(clock.today())
    found = [first]
    while len(found) < count:
        first, _ = month_of(first - timedelta(days=1))
        found.append(first)
    return found[::-1]


def by_month(
    db: Session, team_id: uuid.UUID, count: int, *, client_id: uuid.UUID | None = None
) -> list[CostMonth]:
    """Every month is there, also one without costs: a gap would look like a mistake."""
    firsts = months_until_now(count)
    month = func.date_trunc("month", UsageDay.day)
    query = (
        select(month, Project.id, Project.name, Client.id, Client.name, func.sum(UsageDay.quantity))
        .join(Project, Project.id == UsageDay.project_id)
        .outerjoin(Client, Client.id == Project.client_id)
        .where(
            UsageDay.team_id == team_id,
            UsageDay.kind.in_(["ENVIRONMENT", "COPY"]),
            UsageDay.day >= firsts[0],
        )
        .group_by(month, Project.id, Project.name, Client.id, Client.name)
        .order_by(Project.name, Project.id)
    )
    if client_id is not None:
        query = query.where(Project.client_id == client_id)
    found: dict[date, list[ProjectCost]] = defaultdict(list)
    for at, project_id, project, of_client, client, usd in db.execute(query):
        if usd > Decimal("0.005"):
            found[at.date()].append(
                ProjectCost(
                    project_id=project_id,
                    project=project,
                    client_id=of_client,
                    client=client,
                    usd=cents(usd),
                )
            )
    return [CostMonth(first=first, projects=found[first]) for first in firsts]
