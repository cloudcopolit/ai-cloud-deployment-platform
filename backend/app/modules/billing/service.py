"""The billing page of a team: what it uses, what that costs, its plan, its limits, its invoices."""

from __future__ import annotations

import uuid
from calendar import monthrange
from dataclasses import replace
from decimal import Decimal

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.config import settings
from app.core.errors import BadRequest, Conflict, Forbidden, NotFound, ServiceUnavailable
from app.core.permissions import access_to, require
from app.deploy.live import live_deployments
from app.integrations.payments import PaymentProvider
from app.models import (
    AWSAccount,
    BillingAccount,
    Environment,
    Invoice,
    InvoiceLine,
    Payment,
    Plan,
    PriceVersion,
    Project,
    Refund,
    Team,
    User,
)
from app.modules.billing import budget, catalog, clock, invoices, payments, runs, usage
from app.modules.billing.costs import by_month
from app.modules.billing.prices import ZERO, Prices, Use, cents, month_lines
from app.modules.billing.public import limits_of
from app.modules.billing.schemas import (
    BillingDetails,
    BillingRead,
    Buyer,
    CostAccount,
    CostMonth,
    InvoiceRead,
    LineRead,
    MonthRead,
    PaymentRead,
    PlanOffer,
    PricesRead,
    RunsRead,
    SpendingLimits,
    SpendingLimitsRead,
    SpendRead,
)


def _may_read(db: Session, team_id: uuid.UUID, user: User) -> bool:
    """Who pays, and admins, who see it and change nothing. Returns whether the caller may
    change something."""
    access = access_to(db, user, team_id)
    if not access.permissions & {"billing", "connections"} and access.role != "ADMIN":
        raise Forbidden(
            f"Your role ({access.role.lower()}) may not see what the team pays.",
            details={"permission": "billing"},
        )
    return "billing" in access.permissions


def _account(db: Session, team_id: uuid.UUID) -> BillingAccount:
    """Made with the first thing a team decides."""
    account = db.get(BillingAccount, team_id, with_for_update=True)
    if account is None:
        account = BillingAccount(team_id=team_id, extra_ai_runs=0, budget_stops=False)
        db.add(account)
        db.flush()
    return account


# ───────────────────────── reading ─────────────────────────
def _today_for_a_month(db: Session, team_id: uuid.UUID) -> list[Use]:
    """Every day of this month as the newest one we know."""
    today = clock.today()
    known = usage.uses_between(db, team_id, today - usage.DAY, today)
    newest = max((use.day for use in known if use.kind != "AI_RUNS"), default=None)
    like = [use for use in known if use.day == newest and use.kind != "AI_RUNS"]
    days = usage.days_between(*usage.month_of(today))
    return [replace(use, day=day) for day in days for use in like]


def _offers(db: Session, team_id: uuid.UUID, now_has: uuid.UUID | None) -> list[PlanOffer]:
    """What can be chosen, and the version the team has if that one is no longer sold."""
    versions = catalog.live_versions(db)
    if now_has is not None and now_has not in {version.id for _, version in versions}:
        own = db.get_one(PriceVersion, now_has)
        versions = [(db.get_one(Plan, own.plan_id), own), *versions]
    uses = _today_for_a_month(db, team_id)
    names = {use.project_id: use.label.partition(" / ")[0] for use in uses if use.project_id}
    first, last = usage.month_of(clock.today())

    def a_month(prices: Prices, currency: str) -> Decimal | None:
        if not uses or prices.is_free:
            return None
        lines = month_lines(
            prices,
            currency,
            uses,
            days=usage.days_between(first, last),
            length=monthrange(first.year, first.month)[1],
            projects=names,
        )
        return sum((line.amount for line in lines), ZERO)

    return [
        PlanOffer(
            code=plan.code,
            name=plan.name,
            price_version_id=version.id,
            currency=version.currency,
            prices=PricesRead.of(prices),
            limits=limits_of(plan),
            current=version.id == now_has,
            a_month_like_today=a_month(prices, version.currency),
        )
        for plan, version in versions
        for prices in (catalog.prices_of(version),)
    ]


def _month(db: Session, team_id: uuid.UUID, currency: str) -> MonthRead:
    today = clock.today()
    first, last = usage.month_of(today)
    lines = [line for part in usage.month(db, team_id, first, today) for line in part.lines]
    return MonthRead(
        first=first,
        last=last,
        lines=[LineRead.model_validate(line) for line in lines],
        total=sum((line.amount for line in lines), ZERO),
        currency=currency,
    )


def read(db: Session, team_id: uuid.UUID, user: User) -> BillingRead:
    may_change = _may_read(db, team_id, user)
    team = db.get_one(Team, team_id)
    found = catalog.subscription_of(db, team_id)
    subscription, plan = found or (None, None)
    version_id = subscription.price_version_id if subscription else None
    offers = _offers(db, team_id, version_id) if settings.billing_enabled else []
    currency = next((offer.currency for offer in offers if offer.current), "USD")
    account = db.get(BillingAccount, team_id)
    so_far, expected = budget.spend(db, team_id)
    listed = db.scalars(
        select(Invoice).where(Invoice.team_id == team_id).order_by(Invoice.number.desc()).limit(36)
    )
    accounts = db.scalars(
        select(AWSAccount)
        .where(AWSAccount.team_id == team_id, AWSAccount.status == "ACTIVE")
        .order_by(AWSAccount.connected_at)
    )
    return BillingRead(
        enabled=settings.billing_enabled,
        may_change=may_change,
        plan=plan.code if plan else None,
        plan_name=plan.name if plan else None,
        plans=offers,
        month=_month(db, team_id, currency) if settings.billing_enabled else None,
        runs=RunsRead(
            made=runs.this_month(db, team_id),
            included=runs.free(db, team_id) if settings.billing_enabled else None,
        ),
        spend=SpendRead(so_far=cents(so_far), expected=cents(expected)),
        details=BillingDetails.model_validate(account) if account else BillingDetails(),
        limits=SpendingLimitsRead.model_validate(account) if account else SpendingLimitsRead(),
        credit=invoices.credit_of(db, team_id, currency),
        unpaid_since=team.unpaid_since,
        invoices=[invoices.summary(invoice) for invoice in listed],
        accounts=[CostAccount.model_validate(one) for one in accounts],
    )


def costs(db: Session, team_id: uuid.UUID, user: User, months: int) -> list[CostMonth]:
    _may_read(db, team_id, user)
    return by_month(db, team_id, months)


def read_invoice(
    db: Session, invoice_id: uuid.UUID, user: User, provider: PaymentProvider | None
) -> InvoiceRead:
    invoice = db.get(Invoice, invoice_id)
    if invoice is None:
        raise NotFound("Invoice not found.")
    may_pay = _may_read(db, invoice.team_id, user)
    lines = db.scalars(
        select(InvoiceLine)
        .where(InvoiceLine.invoice_id == invoice.id)
        .order_by(InvoiceLine.position)
    )
    back = (
        select(func.coalesce(func.sum(Refund.amount), 0))
        .where(Refund.payment_id == Payment.id, Refund.status == "DONE")
        .correlate(Payment)
        .scalar_subquery()
    )
    paid = db.execute(
        select(Payment, back)
        .where(Payment.invoice_id == invoice.id, Payment.status != "STARTED")
        .order_by(Payment.created_at)
    ).all()
    return InvoiceRead(
        **invoices.summary(invoice).model_dump(),
        team_id=invoice.team_id,
        plan_name=invoice.plan_name,
        lines=[LineRead.model_validate(line) for line in lines],
        subtotal=invoice.subtotal,
        credit=invoice.credit,
        tax_percent=invoice.tax_percent,
        tax=invoice.tax,
        seller=invoice.seller,
        buyer=Buyer.model_validate(invoice.buyer),
        void_reason=invoice.void_reason,
        payments=[
            PaymentRead.model_validate(payment).model_copy(update={"refunded": refunded})
            for payment, refunded in paid
        ],
        can_pay_online=may_pay and payments.can_pay_online(provider, invoice),
        bank_details=settings.billing_bank_details or None if invoice.status == "OPEN" else None,
    )


# ───────────────────────── deciding ─────────────────────────
def _note(
    db: Session,
    team_id: uuid.UUID,
    user: User,
    request: Request | None,
    action: str,
    **details: object,
) -> None:
    audit.record(
        db,
        team_id=team_id,
        action=action,
        target_type="team",
        target_id=team_id,
        actor_user_id=user.id,
        request=audit.request_info(request),
        details=details,
    )


def _too_much_for(db: Session, team_id: uuid.UUID, plan: Plan) -> str | None:
    """What has to go before the team can have this plan. Nobody but the team decides what: it is
    destroyed, or detached and goes on without CloudPilot."""
    limits = limits_of(plan)
    live = live_deployments()
    rows = db.execute(
        select(Project.id, Project.name, Environment.name, Environment.size)
        .join(Environment, Environment.project_id == Project.id)
        .join(live, live.c.environment_id == Environment.id)
        .where(
            Project.team_id == team_id,
            Environment.archived_at.is_(None),
            Environment.preview_of_id.is_(None),
        )
        .order_by(Project.name, Environment.name)
    ).all()
    projects = {id_: name for id_, name, _, _ in rows}
    said = []
    if limits.max_projects is not None and len(projects) > limits.max_projects:
        said.append(
            f"Applications of {len(projects)} projects run: {', '.join(projects.values())}."
        )
    for id_, name in projects.items():
        here = [environment for one, _, environment, _ in rows if one == id_]
        if limits.max_environments is not None and len(here) > limits.max_environments:
            said.append(f"{name} runs in {', '.join(here)}.")
    if not limits.production:
        said += [
            f"{name} / {e} is a production environment."
            for _, name, e, size in rows
            if size == "production"
        ]
    if not said:
        return None
    return " ".join(
        [
            f"The plan {plan.name} holds less than what runs now.",
            *said,
            "Destroy what you do not need, or detach what should go on without CloudPilot.",
        ]
    )


def choose_plan(
    db: Session,
    team_id: uuid.UUID,
    user: User,
    price_version_id: uuid.UUID,
    request: Request | None = None,
) -> None:
    require(db, user, team_id, "billing")
    if not settings.billing_enabled:
        raise ServiceUnavailable("Plans cannot be chosen yet.")
    db.get_one(Team, team_id, with_for_update=True)
    version = db.get(PriceVersion, price_version_id)
    if version is None or version.status != "LIVE":
        raise Conflict("These prices are not offered any more. Look at the new ones first.")
    plan = db.get_one(Plan, version.plan_id)
    before = catalog.subscription_of(db, team_id)
    if before is not None and before[0].price_version_id == version.id:
        raise Conflict(f"Your team has the plan {plan.name} already.")
    if not catalog.prices_of(version).is_free:
        account = db.get(BillingAccount, team_id)
        if account is None or not account.name:
            raise BadRequest("Say first who the invoices are for.", details={"needs": "details"})
        _same_currency(db, team_id, version.currency)
    if (reason := _too_much_for(db, team_id, plan)) is not None:
        raise Conflict(reason)
    catalog.begin(db, team_id, plan, version)
    details = {"plan": plan.name, "prices": version.number}
    if before is not None:
        details["before"] = before[1].name
    _note(db, team_id, user, request, "PLAN_CHOSEN", **details)
    db.commit()


def _same_currency(db: Session, team_id: uuid.UUID, currency: str) -> None:
    """One month has one invoice, and one invoice one currency."""
    today = clock.today()
    parts = usage.month(db, team_id, today.replace(day=1), today)
    other = {part.version.currency for part in parts if part.lines} - {currency}
    if other:
        raise Conflict(
            f"This month is counted in {other.pop()} already. The currency can change from the "
            "first day of next month."
        )


def set_details(
    db: Session,
    team_id: uuid.UUID,
    user: User,
    data: BillingDetails,
    request: Request | None = None,
) -> None:
    require(db, user, team_id, "billing")
    found = catalog.subscription_of(db, team_id)
    if not data.name and found is not None and found[1].code != "FREE":
        raise BadRequest("An invoice needs a name.")
    account = _account(db, team_id)
    account.name, account.address = data.name, data.address
    account.tax_id, account.phone = data.tax_id, data.phone
    _note(db, team_id, user, request, "BILLING_DETAILS_CHANGED")
    db.commit()


def set_limits(
    db: Session,
    team_id: uuid.UUID,
    user: User,
    data: SpendingLimits,
    request: Request | None = None,
) -> None:
    """How much a team wants to spend at most: runs with AI beyond the plan, and money at AWS."""
    require(db, user, team_id, "billing")
    if data.budget_stops and data.budget_usd is None:
        raise BadRequest("Name the amount that must not be exceeded.")
    account = _account(db, team_id)
    if account.budget_usd != data.budget_usd:
        account.budget_told = 0
    account.extra_ai_runs = data.extra_ai_runs
    account.budget_usd, account.budget_stops = data.budget_usd, data.budget_stops
    _note(
        db,
        team_id,
        user,
        request,
        "SPENDING_LIMITS_SET",
        extra_ai_runs=data.extra_ai_runs,
        budget_usd=float(data.budget_usd) if data.budget_usd is not None else None,
        stops=data.budget_stops,
    )
    db.commit()


def read_costs(
    db: Session, account_id: uuid.UUID, user: User, on: bool, request: Request | None = None
) -> CostAccount:
    """Read once a day what CloudPilot's resources really cost in this account. AWS takes a cent
    for each time, from the customer, so somebody has to want it."""
    account = db.get(AWSAccount, account_id)
    if account is None or account.status == "DISCONNECTED":
        raise NotFound("AWS account not found.")
    require(db, user, account.team_id, "connections")
    if account.reads_costs != on:
        account.reads_costs, account.costs_error = on, None
        if on:
            account.costs_read_at = None  # soon
        _note(
            db,
            account.team_id,
            user,
            request,
            "COST_READING_ON" if on else "COST_READING_OFF",
            account=account.aws_account_id,
        )
        db.commit()
    return CostAccount.model_validate(account)
