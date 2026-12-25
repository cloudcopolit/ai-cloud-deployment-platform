"""Money, as the staff see and change it. Prices, and whatever gives away more than a set amount,
need a second person. Nothing here changes what an invoice says."""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import BadRequest, Conflict, NotFound
from app.models import (
    BillingAccount,
    Credit,
    Invoice,
    Payment,
    PaymentEvent,
    Plan,
    PriceVersion,
    Refund,
    StaffChange,
    StaffUser,
    Subscription,
    Team,
    UsageDay,
)
from app.modules.billing import budget, catalog, clock, invoices, payments, usage
from app.modules.billing.costs import months_until_now
from app.modules.billing.prices import ZERO, cents, money
from app.modules.billing.schemas import BillingDetails, PricesRead
from app.modules.billing.usage import start_of
from app.ops import changes
from app.ops.permissions import require
from app.ops.record import record
from app.ops.schemas import (
    BillingOverview,
    CreditGive,
    CreditRow,
    CustomerBilling,
    EventRow,
    InvoiceRow,
    MoneyMonth,
    MoneyRow,
    MoreTime,
    Outcome,
    PaymentRow,
    PricesPropose,
    PriceVersionRead,
    RefundAsk,
    RefundRow,
    TransferNote,
)

MONTH = timedelta(days=30)


def _team(db: Session, team_id: uuid.UUID) -> Team:
    team = db.get(Team, team_id)
    if team is None:
        raise NotFound("Team not found.")
    return team


# ───────────────────────── reading ─────────────────────────
def _invoice_rows(db: Session, *conditions: Any, limit: int = 100) -> list[InvoiceRow]:
    rows = db.execute(
        select(Invoice, Team.name)
        .join(Team, Team.id == Invoice.team_id)
        .where(*conditions)
        .order_by(Invoice.due_at.desc(), Invoice.number.desc())
        .limit(limit)
    ).all()
    return [
        InvoiceRow(
            **invoices.summary(invoice).model_dump(),
            team_id=invoice.team_id,
            team_name=name,
        )
        for invoice, name in rows
    ]


def _months(db: Session, count: int = 6) -> list[MoneyMonth]:
    firsts = months_until_now(count)
    day = func.date_trunc("month", UsageDay.day)
    aws = {
        at.date(): usd
        for at, usd in db.execute(
            select(day, func.sum(UsageDay.quantity))
            .where(UsageDay.kind == "ENVIRONMENT", UsageDay.day >= firsts[0])
            .group_by(day)
        )
    }
    # months are those of UTC, whatever the database thinks the time is
    settled = func.date_trunc("month", func.timezone("UTC", Payment.settled_at))
    paid: dict[date, list[MoneyRow]] = defaultdict(list)
    for at, currency, amount in db.execute(
        select(settled, Payment.currency, func.sum(Payment.amount))
        .where(Payment.status == "PAID", Payment.settled_at >= start_of(firsts[0]))
        .group_by(settled, Payment.currency)
        .order_by(Payment.currency)
    ):
        paid[at.date()].append(MoneyRow(currency=currency, amount=amount))
    return [
        MoneyMonth(first=first, aws_usd=cents(aws.get(first, ZERO)), paid=paid[first])
        for first in firsts
    ]


def overview(db: Session, staff: StaffUser) -> BillingOverview:
    require(staff, "billing")
    since = clock.now() - MONTH
    paid = db.execute(
        select(Payment.currency, func.sum(Payment.amount))
        .where(Payment.status == "PAID", Payment.settled_at > since)
        .group_by(Payment.currency)
        .order_by(Payment.currency)
    )
    aws = db.scalar(
        select(func.coalesce(func.sum(UsageDay.quantity), 0)).where(
            UsageDay.kind == "ENVIRONMENT", UsageDay.day > since.date()
        )
    )
    paying = db.scalar(
        select(func.count())
        .select_from(Subscription)
        .where(Subscription.status.in_(catalog.IN_FORCE), Subscription.price_at_subscription > 0)
    )
    unmatched = db.scalars(
        select(PaymentEvent)
        .where(PaymentEvent.outcome.in_(["unknown", "mismatch"]))
        .order_by(PaymentEvent.received_at.desc())
        .limit(20)
    )
    refunds = db.execute(
        select(Refund, Payment.currency, Team.id, Team.name)
        .join(Payment, Payment.id == Refund.payment_id)
        .join(Team, Team.id == Payment.team_id)
        .order_by(Refund.created_at.desc())
        .limit(20)
    ).all()
    return BillingOverview(
        enabled=settings.billing_enabled,
        alone_up_to_usd=settings.billing_alone_up_to_usd,
        paying_teams=paying or 0,
        paid_30_days=[MoneyRow(currency=currency, amount=amount) for currency, amount in paid],
        aws_30_days_usd=cents(aws or ZERO),
        months=_months(db),
        open=_invoice_rows(db, Invoice.status == "OPEN"),
        unmatched=[EventRow.model_validate(event) for event in unmatched],
        refunds=[
            RefundRow(
                id=refund.id,
                team_id=team_id,
                team_name=team,
                amount=refund.amount,
                currency=currency,
                reason=refund.reason,
                status=refund.status,
                error=refund.error,
                created_at=refund.created_at,
            )
            for refund, currency, team_id, team in refunds
        ],
    )


def _given_back(db: Session, payment_id: uuid.UUID) -> Decimal:
    return db.scalar(
        select(func.coalesce(func.sum(Refund.amount), 0)).where(
            Refund.payment_id == payment_id, Refund.status != "FAILED"
        )
    ) or Decimal(0)


def _currency(db: Session, team_id: uuid.UUID) -> tuple[Plan | None, PriceVersion | None, str]:
    found = catalog.subscription_of(db, team_id)
    if found is None:
        return None, None, "USD"
    version = db.get(PriceVersion, found[0].price_version_id) if found[0].price_version_id else None
    return found[1], version, version.currency if version else "USD"


def of_customer(db: Session, staff: StaffUser, team_id: uuid.UUID) -> CustomerBilling:
    require(staff, "billing")
    team = _team(db, team_id)
    plan, version, currency = _currency(db, team_id)
    today = clock.today()
    parts = usage.month(db, team_id, today.replace(day=1), today)
    so_far, expected = budget.spend(db, team_id)
    account = db.get(BillingAccount, team_id)
    paid = db.scalars(
        select(Payment)
        .where(Payment.team_id == team_id)
        .order_by(Payment.created_at.desc())
        .limit(50)
    ).all()
    credits_ = db.scalars(
        select(Credit).where(Credit.team_id == team_id).order_by(Credit.created_at.desc()).limit(50)
    )
    return CustomerBilling(
        plan=plan.name if plan else None,
        price_version=version.number if version else None,
        currency=currency,
        this_month=sum((line.amount for part in parts for line in part.lines), ZERO),
        aws_so_far_usd=cents(so_far),
        aws_expected_usd=cents(expected),
        credit=invoices.credit_of(db, team_id, currency),
        unpaid_since=team.unpaid_since,
        details=BillingDetails.model_validate(account) if account else BillingDetails(),
        invoices=_invoice_rows(db, Invoice.team_id == team_id, limit=50),
        payments=[
            PaymentRow(
                **{
                    key: getattr(payment, key)
                    for key in PaymentRow.model_fields
                    if key != "refunded"
                },
                refunded=_given_back(db, payment.id),
            )
            for payment in paid
        ],
        credits=[CreditRow.model_validate(row) for row in credits_],
    )


# ───────────────────────── who may alone ─────────────────────────
def _alone(db: Session, team_id: uuid.UUID, amount: Decimal) -> bool:
    """Whether one person may decide about this much of a team's currency."""
    _, version, _ = _currency(db, team_id)
    rate = catalog.prices_of(version).usd_rate if version else Decimal(1)
    return amount / rate <= settings.billing_alone_up_to_usd


def _named(db: Session, payload: changes.Payload) -> str:
    team = db.get(Team, uuid.UUID(payload["team_id"]))
    return team.name if team else "a team that is gone"


# ───────────────────────── credit ─────────────────────────
def give_credit(db: Session, staff: StaffUser, team_id: uuid.UUID, data: CreditGive) -> Outcome:
    require(staff, "billing")
    _team(db, team_id)
    _, _, currency = _currency(db, team_id)
    lately = db.scalar(
        select(func.coalesce(func.sum(Credit.amount), 0)).where(
            Credit.team_id == team_id,
            Credit.given_by.is_not(None),
            Credit.created_at > clock.now() - MONTH,
        )
    ) or Decimal(0)
    payload = {"team_id": str(team_id), "amount": str(data.amount), "currency": currency}
    # many small ones are a big one
    if not _alone(db, team_id, lately + data.amount):
        return changes.ask(db, staff, "GIVE_CREDIT", payload, data.reason)
    _give_credit(db, staff, payload, data.reason)
    db.commit()
    return Outcome(done=True)


def _give_credit(db: Session, staff: StaffUser, payload: changes.Payload, reason: str) -> None:
    team_id, amount = uuid.UUID(payload["team_id"]), Decimal(payload["amount"])
    db.add(
        Credit(
            id=uuid.uuid4(),
            team_id=team_id,
            currency=payload["currency"],
            amount=amount,
            reason=reason,
            given_by=staff.id,
            created_at=clock.now(),
        )
    )
    record(
        db,
        staff,
        "CREDIT_GIVEN",
        "team",
        team_id,
        team_id=team_id,
        reason=reason,
        details={"amount": money(amount, payload["currency"])},
    )


changes.KINDS["GIVE_CREDIT"] = changes.Kind(
    needs="billing",
    text=lambda db, payload: (
        f"Give {_named(db, payload)} a credit of "
        f"{money(Decimal(payload['amount']), payload['currency'])}"
    ),
    do=lambda db, staff, change: _give_credit(db, staff, change.payload, change.reason),
)


# ───────────────────────── money back ─────────────────────────
def ask_refund(db: Session, staff: StaffUser, payment_id: uuid.UUID, data: RefundAsk) -> Outcome:
    require(staff, "billing")
    payment = _refundable(db, payment_id, data.amount)
    payload = {
        "team_id": str(payment.team_id),
        "payment_id": str(payment.id),
        "amount": str(data.amount),
        "currency": payment.currency,
    }
    if not _alone(db, payment.team_id, _given_back(db, payment.id) + data.amount):
        return changes.ask(db, staff, "REFUND", payload, data.reason)
    _refund(db, staff, payload, data.reason, asked_by=staff.id, agreed_by=None)
    db.commit()
    return Outcome(done=True)


def _refundable(db: Session, payment_id: uuid.UUID, amount: Decimal) -> Payment:
    payment = db.get(Payment, payment_id, with_for_update=True, populate_existing=True)
    if payment is None:
        raise NotFound("Payment not found.")
    if payment.status != "PAID":
        raise Conflict("Nothing was paid here.")
    if payment.provider == "bank":
        raise BadRequest(
            "This came by bank transfer. Send it back from the bank, or give the team a credit."
        )
    left = payment.amount - _given_back(db, payment.id)
    if amount > left:
        raise BadRequest(f"Only {money(left, payment.currency)} of this payment are left.")
    return payment


def _refund(
    db: Session,
    staff: StaffUser,
    payload: changes.Payload,
    reason: str,
    *,
    asked_by: uuid.UUID,
    agreed_by: uuid.UUID | None,
) -> None:
    amount = Decimal(payload["amount"])
    payment = _refundable(db, uuid.UUID(payload["payment_id"]), amount)
    db.add(
        Refund(
            id=uuid.uuid4(),
            payment_id=payment.id,
            amount=amount,
            reason=reason,
            asked_by=asked_by,
            agreed_by=agreed_by,
        )
    )
    record(
        db,
        staff,
        "REFUND_ORDERED",
        "payment",
        payment.id,
        team_id=payment.team_id,
        reason=reason,
        details={"amount": money(amount, payment.currency)},
    )


def _agreed_refund(db: Session, staff: StaffUser, change: StaffChange) -> None:
    _refund(db, staff, change.payload, change.reason, asked_by=change.asked_by, agreed_by=staff.id)


changes.KINDS["REFUND"] = changes.Kind(
    needs="billing",
    text=lambda db, payload: (
        f"Send {money(Decimal(payload['amount']), payload['currency'])} back to "
        f"{_named(db, payload)}"
    ),
    do=_agreed_refund,
)


# ───────────────────────── invoices ─────────────────────────
def _open_invoice(db: Session, invoice_id: uuid.UUID) -> Invoice:
    invoice = db.get(Invoice, invoice_id, with_for_update=True, populate_existing=True)
    if invoice is None:
        raise NotFound("Invoice not found.")
    if invoice.status != "OPEN":
        raise Conflict("This invoice is not open any more.")
    return invoice


def _about(invoice: Invoice, **more: str) -> changes.Payload:
    return {
        "team_id": str(invoice.team_id),
        "invoice_id": str(invoice.id),
        "invoice": invoices.name_of(invoice.number),
        "amount": str(invoice.total),
        "currency": invoice.currency,
        **more,
    }


def note_transfer(
    db: Session, staff: StaffUser, invoice_id: uuid.UUID, data: TransferNote
) -> Outcome:
    """The money of an invoice arrived on the bank account."""
    require(staff, "billing")
    invoice = _open_invoice(db, invoice_id)
    payload = _about(invoice, reference=data.reference.strip())
    if not _alone(db, invoice.team_id, invoice.total):
        return changes.ask(db, staff, "NOTE_BANK_TRANSFER", payload, data.reason)
    _note_transfer(db, staff, payload, data.reason)
    db.commit()
    return Outcome(done=True)


def _note_transfer(db: Session, staff: StaffUser, payload: changes.Payload, reason: str) -> None:
    invoice = _open_invoice(db, uuid.UUID(payload["invoice_id"]))
    payments.note_transfer(db, invoice, payload["reference"])
    _record_invoice(db, staff, invoice, "TRANSFER_NOTED", reason, reference=payload["reference"])


def _record_invoice(
    db: Session, staff: StaffUser, invoice: Invoice, action: str, reason: str, **details: str
) -> None:
    record(
        db,
        staff,
        action,
        "invoice",
        invoice.id,
        team_id=invoice.team_id,
        reason=reason,
        details={"invoice": invoices.name_of(invoice.number), **details},
    )


changes.KINDS["NOTE_BANK_TRANSFER"] = changes.Kind(
    needs="billing",
    text=lambda db, payload: (
        f"Note that {_named(db, payload)} paid {payload['invoice']} "
        f"({money(Decimal(payload['amount']), payload['currency'])}) by bank, "
        f"{payload['reference']}"
    ),
    do=lambda db, staff, change: _note_transfer(db, staff, change.payload, change.reason),
)


def take_back(db: Session, staff: StaffUser, invoice_id: uuid.UUID, reason: str) -> Outcome:
    """The invoice was wrong. The worker writes a new one for the same month."""
    require(staff, "billing")
    invoice = _open_invoice(db, invoice_id)
    if not _alone(db, invoice.team_id, invoice.total):
        return changes.ask(db, staff, "TAKE_BACK_INVOICE", _about(invoice), reason)
    _take_back(db, staff, invoice, reason)
    db.commit()
    return Outcome(done=True)


def _take_back(db: Session, staff: StaffUser, invoice: Invoice, reason: str) -> None:
    invoices.take_back(db, invoice, reason)
    _record_invoice(db, staff, invoice, "INVOICE_TAKEN_BACK", reason)


changes.KINDS["TAKE_BACK_INVOICE"] = changes.Kind(
    needs="billing",
    text=lambda db, payload: (
        f"Take back {payload['invoice']} of {_named(db, payload)} "
        f"({money(Decimal(payload['amount']), payload['currency'])})"
    ),
    do=lambda db, staff, change: _take_back(
        db, staff, _open_invoice(db, uuid.UUID(change.payload["invoice_id"])), change.reason
    ),
)


def more_time(db: Session, staff: StaffUser, invoice_id: uuid.UUID, data: MoreTime) -> None:
    require(staff, "billing")
    invoice = _open_invoice(db, invoice_id)
    invoice.due_at = max(invoice.due_at, clock.now()) + timedelta(days=data.days)
    invoice.reminded_at = None
    db.flush()
    invoices.go_on(db, invoice.team_id)
    _record_invoice(
        db,
        staff,
        invoice,
        "INVOICE_DUE_LATER",
        data.reason,
        until=invoice.due_at.date().isoformat(),
    )
    db.commit()


# ───────────────────────── prices ─────────────────────────
def list_prices(db: Session, staff: StaffUser) -> list[PriceVersionRead]:
    require(staff, "billing")
    teams = (
        select(func.count())
        .where(
            Subscription.price_version_id == PriceVersion.id,
            Subscription.status.in_(catalog.IN_FORCE),
        )
        .correlate(PriceVersion)
        .scalar_subquery()
    )
    rows = db.execute(
        select(PriceVersion, Plan, StaffUser.github_login, teams)
        .join(Plan, Plan.id == PriceVersion.plan_id)
        .outerjoin(StaffUser, StaffUser.id == PriceVersion.made_by)
        .order_by(Plan.code, PriceVersion.number.desc())
    ).all()
    return [
        PriceVersionRead(
            id=version.id,
            plan=plan.code,
            plan_name=plan.name,
            number=version.number,
            currency=version.currency,
            usd_rate=catalog.prices_of(version).usd_rate,
            prices=PricesRead.of(catalog.prices_of(version)),
            status=version.status,
            note=version.note,
            made_by=login,
            created_at=version.created_at,
            published_at=version.published_at,
            retired_at=version.retired_at,
            teams=count or 0,
        )
        for version, plan, login, count in rows
    ]


def propose_prices(db: Session, staff: StaffUser, data: PricesPropose) -> Outcome:
    """New prices for whoever chooses the plan from then on. Always two people."""
    require(staff, "billing")
    plan = db.scalar(select(Plan).where(Plan.code == data.plan).with_for_update())
    if plan is None:
        raise NotFound("Plan not found.")
    newest = db.scalar(select(func.max(PriceVersion.number)).where(PriceVersion.plan_id == plan.id))
    version = PriceVersion(
        id=uuid.uuid4(),
        plan_id=plan.id,
        number=(newest or 0) + 1,
        currency=data.currency,
        prices=data.prices.model_dump(mode="json"),
        note=data.reason,
        made_by=staff.id,
    )
    db.add(version)
    db.flush()
    return changes.ask(
        db, staff, "PUBLISH_PRICES", {"price_version_id": str(version.id)}, data.reason
    )


def _version(db: Session, payload: changes.Payload) -> PriceVersion:
    return db.get_one(PriceVersion, uuid.UUID(payload["price_version_id"]))


def _prices_text(db: Session, payload: changes.Payload) -> str:
    version = _version(db, payload)
    plan = db.get_one(Plan, version.plan_id)
    return f"Publish prices {version.number} of {plan.name}, in {version.currency}"


def _publish(db: Session, staff: StaffUser, change: StaffChange) -> None:
    version = _version(db, change.payload)
    plan = db.get_one(Plan, version.plan_id)
    now = clock.now()
    db.execute(
        update(PriceVersion)
        .where(
            PriceVersion.plan_id == version.plan_id,
            PriceVersion.currency == version.currency,
            PriceVersion.status == "LIVE",
        )
        .values(status="RETIRED", retired_at=now)
    )
    version.status, version.published_at = "LIVE", now
    if version.currency == "USD":
        plan.monthly_price = catalog.prices_of(version).project
    db.flush()
    record(
        db,
        staff,
        "PRICES_PUBLISHED",
        "prices",
        version.id,
        reason=change.reason,
        details={"plan": plan.name, "number": version.number, "currency": version.currency},
    )


def _refuse_prices(db: Session, payload: changes.Payload) -> None:
    _version(db, payload).status = "REFUSED"


changes.KINDS["PUBLISH_PRICES"] = changes.Kind(
    needs="billing", text=_prices_text, do=_publish, refused=_refuse_prices
)
