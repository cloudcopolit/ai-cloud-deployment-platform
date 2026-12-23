"""Invoices: made from the days of use after a month is over, paid within 14 days, or new work of
the team waits (ADR-071). Nothing here ever touches an application."""

from __future__ import annotations

import logging
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import and_, func, or_, select, text, update
from sqlalchemy.orm import Session

from app.alerts import tell
from app.alerts.send import NotSentError, mail
from app.core import audit
from app.core.config import settings
from app.core.permissions import ROLES
from app.models import (
    BillingAccount,
    Credit,
    Invoice,
    InvoiceLine,
    Payment,
    Plan,
    Subscription,
    Team,
    TeamMember,
    User,
)
from app.modules.billing import clock, usage
from app.modules.billing.prices import ZERO, cents, money
from app.modules.billing.schemas import InvoiceSummary

logger = logging.getLogger("cloudpilot.billing")
# AWS goes on counting the last days of a month for a while
ISSUED_ON_DAY = 3
TIME_TO_PAY = timedelta(days=14)
REMINDED_BEFORE = timedelta(days=3)
MONTHS_BACK = 3  # if no worker ran for a while


def name_of(number: int) -> str:
    return f"CP-{number:06d}"


def credit_of(db: Session, team_id: uuid.UUID, currency: str) -> Decimal:
    return db.scalar(
        select(func.coalesce(func.sum(Credit.amount), 0)).where(
            Credit.team_id == team_id, Credit.currency == currency
        )
    ) or Decimal(0)


def summary(invoice: Invoice) -> InvoiceSummary:
    return InvoiceSummary(
        id=invoice.id,
        name=name_of(invoice.number),
        period_start=invoice.period_start,
        period_end=invoice.period_end,
        total=invoice.total,
        currency=invoice.currency,
        status=invoice.status,
        issued_at=invoice.issued_at,
        due_at=invoice.due_at,
        late=invoice.status == "OPEN" and invoice.due_at < clock.now(),
        paid_at=invoice.paid_at,
    )


# ───────────────────────── making one ─────────────────────────
def issue(db: Session, team: Team, first: date, last: date) -> Invoice | None:
    """The invoice for these days of one month; None if they cost nothing. The caller commits."""
    parts = [part for part in usage.month(db, team.id, first, last) if part.lines]
    if not parts:
        return None
    currency = parts[-1].version.currency
    subtotal = sum((line.amount for part in parts for line in part.lines), ZERO)
    credit = min(credit_of(db, team.id, currency), subtotal)
    percent = settings.billing_tax_percent
    tax = cents((subtotal - credit) * percent / 100)
    account = db.get(BillingAccount, team.id)
    # numbers have no gaps, so two invoices are never made at the same moment
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext('invoice-number'))"))
    number = (db.scalar(select(func.max(Invoice.number))) or 0) + 1
    total = subtotal - credit + tax
    invoice = Invoice(
        id=uuid.uuid4(),
        number=number,
        team_id=team.id,
        plan_name=parts[-1].plan.name,
        period_start=first,
        period_end=last,
        currency=currency,
        subtotal=subtotal,
        credit=credit,
        tax_percent=percent,
        tax=tax,
        total=total,
        seller=settings.billing_seller,
        buyer={
            "name": (account and account.name) or team.name,
            "address": account.address if account else None,
            "tax_id": account.tax_id if account else None,
        },
        status="OPEN" if total else "PAID",
        issued_at=clock.now(),
        due_at=clock.now() + TIME_TO_PAY,
        paid_at=None if total else clock.now(),
    )
    db.add(invoice)
    db.flush()
    lines = [(part, line) for part in parts for line in part.lines]
    for position, (part, line) in enumerate(lines, start=1):
        db.add(
            InvoiceLine(
                invoice_id=invoice.id,
                position=position,
                price_version_id=part.version.id,
                kind=line.kind,
                project_id=line.project_id,
                project=line.project,
                text=line.text if len(parts) == 1 else f"{line.text} ({part.plan.name})",
                how=line.how,
                amount=line.amount,
            )
        )
    if credit:
        db.add(
            Credit(
                team_id=team.id,
                currency=currency,
                amount=-credit,
                reason=f"Used for {name_of(number)}.",
                invoice_id=invoice.id,
            )
        )
    _note(db, invoice, "INVOICE_ISSUED", {"total": money(total, currency)})
    db.flush()
    return invoice


def issue_due(db: Session) -> list[Invoice]:
    """An invoice for every month that is over and has none, for teams with a plan that costs
    something."""
    today = clock.today()
    made: list[Invoice] = []
    month = today.replace(day=1)
    for back in range(MONTHS_BACK):
        first, last = usage.month_of(month - timedelta(days=1))
        month = first
        if back == 0 and today.day < ISSUED_ON_DAY:
            continue
        there = select(Invoice.team_id).where(
            Invoice.period_start == first, Invoice.status != "VOID"
        )
        teams = db.scalars(
            select(Team)
            .where(
                Team.id.in_(
                    select(Subscription.team_id)
                    .join(Plan, Plan.id == Subscription.plan_id)
                    .where(
                        Plan.code != "FREE",
                        Subscription.started_at < usage.start_of(last) + usage.DAY,
                        func.coalesce(Subscription.ended_at, clock.now()) >= usage.start_of(first),
                    )
                ),
                Team.id.not_in(there),
                Team.closed_at.is_(None),
            )
            .order_by(Team.id)
        ).all()
        for team in teams:
            # another worker may do the same at this moment
            db.get_one(Team, team.id, with_for_update=True, populate_existing=True)
            if db.scalar(there.where(Invoice.team_id == team.id)) is not None:
                db.rollback()
                continue
            invoice = issue(db, team, first, last)
            db.commit()
            if invoice is not None:
                made.append(invoice)
    return made


# ───────────────────────── telling ─────────────────────────
def payers(db: Session, team_id: uuid.UUID) -> list[User]:
    """Who may pay: the owners, and who has the role for it."""
    roles = [role for role, permissions in ROLES.items() if "billing" in permissions]
    return list(
        db.scalars(
            select(User)
            .join(TeamMember, TeamMember.user_id == User.id)
            .where(TeamMember.team_id == team_id, TeamMember.role.in_(roles))
        )
    )


def page_of(team_id: uuid.UUID, invoice_id: uuid.UUID | None = None) -> str:
    page = f"/team/{team_id}"
    page += f"/invoices/{invoice_id}" if invoice_id else "?tab=billing"
    return f"{settings.frontend_url}{page}"


Letters = list[tuple[str, dict[str, str]]]


def say(db: Session, team_id: uuid.UUID, event: str, message: dict[str, str]) -> Letters:
    """To the channels that want to hear about billing. Returns the mails for everybody who may
    pay, to be sent with ``send`` after the commit: a slow mail server must not hold a lock."""
    tell.about_team(db, team_id, event, message)
    if not settings.smtp_host:
        return []
    return [(person.email, message) for person in payers(db, team_id) if person.email]


def send(letters: Letters) -> None:
    """A mail that could not be sent is not tried again: the page shows the same."""
    for address, message in letters:
        try:
            mail(address, message, "You get this because you may pay for your team.")
        except NotSentError as exc:
            logger.warning("billing_mail_not_sent", extra={"context": {"why": str(exc)}})


def _tell(db: Session, invoice: Invoice, event: str, title: str, words: str) -> Letters:
    page = page_of(invoice.team_id, invoice.id)
    return say(db, invoice.team_id, event, {"title": title, "text": words, "url": page})


def tell_and_remind(db: Session) -> None:
    """A new invoice, one that is due soon, and one that was not paid: then new work waits."""
    soon = clock.now() + REMINDED_BEFORE
    waiting = db.scalars(
        select(Invoice.id)
        .where(Invoice.status == "OPEN")
        .where(
            or_(
                Invoice.told_at.is_(None),
                and_(Invoice.reminded_at.is_(None), Invoice.due_at < soon),
                Invoice.due_at < clock.now(),
            )
        )
        .order_by(Invoice.due_at)
    ).all()
    for id_ in waiting:
        letters = _follow(db, id_)
        db.commit()
        send(letters)


def _follow(db: Session, invoice_id: uuid.UUID) -> Letters:
    invoice = db.get_one(Invoice, invoice_id, with_for_update=True, populate_existing=True)
    if invoice.status != "OPEN":
        return []
    name, amount = name_of(invoice.number), money(invoice.total, invoice.currency)
    due = f"{invoice.due_at:%-d %B %Y}"
    if invoice.told_at is None:
        invoice.told_at = clock.now()
        about = f"{invoice.period_start:%B %Y}"
        words = f"The invoice for {about} is ready: {amount}, to be paid until {due}."
        return _tell(db, invoice, "INVOICE_READY", f"Invoice {name}: {amount}", words)
    if invoice.due_at < clock.now():
        return _stop_new_work(db, invoice)
    if invoice.reminded_at is not None or invoice.due_at - REMINDED_BEFORE > clock.now():
        return []  # another worker was faster
    invoice.reminded_at = clock.now()
    words = (
        f"{amount} are due on {due}. After that day new work of your team waits until the invoice "
        "is paid. What runs keeps running."
    )
    return _tell(db, invoice, "INVOICE_DUE", f"Invoice {name} is due soon", words)


def _stop_new_work(db: Session, invoice: Invoice) -> Letters:
    team = db.get_one(Team, invoice.team_id, with_for_update=True, populate_existing=True)
    if team.unpaid_since is not None or team.closed_at is not None:
        return []
    team.unpaid_since = clock.now()
    _note(db, invoice, "NEW_WORK_STOPPED", {})
    words = (
        "The invoice was not paid in time, so new analyses and deployments wait. Your "
        "applications keep running, and everything works again the moment it is paid."
    )
    name = name_of(invoice.number)
    return _tell(db, invoice, "INVOICE_LATE", f"Invoice {name} was not paid", words)


# ───────────────────────── paying ─────────────────────────
def go_on(db: Session, team_id: uuid.UUID) -> None:
    """Nothing is late any more, so new work goes on. The caller commits."""
    late = db.scalar(
        select(Invoice.id)
        .where(Invoice.team_id == team_id, Invoice.status == "OPEN", Invoice.due_at < clock.now())
        .limit(1)
    )
    if late is None:
        db.execute(update(Team).where(Team.id == team_id).values(unpaid_since=None))


def settle(db: Session, payment: Payment, at: datetime) -> None:
    """The money is there. Paid twice, or paid after the invoice was taken back: it stays the
    team's, as credit. The caller commits."""
    invoice = db.get_one(Invoice, payment.invoice_id, with_for_update=True, populate_existing=True)
    payment.status, payment.settled_at = "PAID", at
    name = name_of(invoice.number)
    if invoice.status != "OPEN":
        reason = f"{name} was paid a second time."
        if invoice.status == "VOID":
            reason = f"{name} was taken back, and paid."
        db.add(
            Credit(
                team_id=payment.team_id,
                currency=payment.currency,
                amount=payment.amount,
                reason=reason,
            )
        )
        return
    invoice.status, invoice.paid_at = "PAID", at
    db.flush()
    amount = money(payment.amount, payment.currency)
    _note(db, invoice, "INVOICE_PAID", {"amount": amount, "by": payment.provider})
    go_on(db, invoice.team_id)


def take_back(db: Session, invoice: Invoice, reason: str) -> None:
    """The invoice was wrong. Its number stays, its credit comes back, and the month can be
    invoiced again. The caller checked who may, and commits."""
    invoice.status, invoice.voided_at, invoice.void_reason = "VOID", clock.now(), reason
    if invoice.credit:
        db.add(
            Credit(
                team_id=invoice.team_id,
                currency=invoice.currency,
                amount=invoice.credit,
                reason=f"{name_of(invoice.number)} was taken back.",
                invoice_id=invoice.id,
            )
        )
    db.flush()
    _note(db, invoice, "INVOICE_VOIDED", {})
    go_on(db, invoice.team_id)


def _note(db: Session, invoice: Invoice, action: str, details: dict[str, str]) -> None:
    audit.record(
        db,
        team_id=invoice.team_id,
        action=action,
        target_type="invoice",
        target_id=invoice.id,
        details={"invoice": name_of(invoice.number), **details},
    )
