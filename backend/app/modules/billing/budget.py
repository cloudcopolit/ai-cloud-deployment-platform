"""The budget a team sets for what everything together may cost at AWS in a month. It warns; and if
the team wants that, a plan that goes above it cannot be approved."""

from __future__ import annotations

import uuid
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.deploy.live import live_deployments
from app.models import BillingAccount, Environment, Project, UsageDay
from app.modules.billing import clock, invoices
from app.modules.billing.prices import money
from app.modules.billing.usage import month_of

WARN_AT = (100, 80)  # percent, the higher first


def spend(db: Session, team_id: uuid.UUID) -> tuple[Decimal, Decimal]:
    """Dollars at AWS this month: until today, and until its end if nothing changes."""
    today = clock.today()
    first, last = month_of(today)
    by_day = dict(
        db.execute(
            select(UsageDay.day, func.sum(UsageDay.quantity))
            .where(
                UsageDay.team_id == team_id,
                UsageDay.kind.in_(["ENVIRONMENT", "COPY"]),
                UsageDay.day.between(first, last),
            )
            .group_by(UsageDay.day)
        ).all()
    )
    so_far = sum(by_day.values(), Decimal(0))
    a_day = by_day.get(today) or by_day.get(today - timedelta(days=1)) or Decimal(0)
    return so_far, so_far + a_day * (last - today).days


def allows(
    db: Session, team_id: uuid.UUID, environment_id: uuid.UUID, monthly_usd: float
) -> tuple[bool, str] | None:
    """Whether a plan stays within the team's budget, in words; None: no budget stops a plan. One
    that costs no more than what runs is never stopped, or nobody could make anything cheaper."""
    account = db.get(BillingAccount, team_id)
    if account is None or account.budget_usd is None or not account.budget_stops:
        return None
    live = live_deployments()
    costs = {
        id_: Decimal(str(usd or 0))
        for id_, usd in db.execute(
            select(Environment.id, live.c.usd)
            .join(live, live.c.environment_id == Environment.id)
            .join(Project, Project.id == Environment.project_id)
            .where(Project.team_id == team_id, Environment.archived_at.is_(None))
        )
    }
    wanted, has = Decimal(str(monthly_usd)), costs.pop(environment_id, Decimal(0))
    total = sum(costs.values(), wanted)
    said = (
        f"With this, everything your team runs at AWS costs about {money(total)} a month; the "
        f"team's budget is {money(account.budget_usd)}."
    )
    return total <= account.budget_usd or wanted <= has, said


def watch(db: Session) -> None:
    """Tell each team once a month at 80 and at 100 percent."""
    today = clock.today()
    teams = db.scalars(
        select(BillingAccount.team_id).where(BillingAccount.budget_usd.is_not(None))
    ).all()
    for team_id in teams:
        account = db.get_one(BillingAccount, team_id, with_for_update=True, populate_existing=True)
        budget = account.budget_usd
        if budget is None:  # it was taken away this moment
            continue
        told_on = account.budget_told_on
        told = (
            account.budget_told if told_on and told_on.replace(day=1) == today.replace(day=1) else 0
        )
        _, expected = spend(db, account.team_id)
        reached = next((at for at in WARN_AT if expected * 100 >= budget * at), 0)
        if reached <= told:
            db.rollback()
            continue
        account.budget_told, account.budget_told_on = reached, today
        over = "above" if reached == 100 else "near"
        letters = invoices.say(
            db,
            account.team_id,
            "BUDGET",
            {
                "title": f"AWS costs are {over} your budget",
                "text": f"If nothing changes, this month comes to about {money(expected)} at AWS. "
                f"Your budget is {money(budget)}.",
                "url": invoices.page_of(account.team_id),
            },
        )
        db.commit()
        invoices.send(letters)
