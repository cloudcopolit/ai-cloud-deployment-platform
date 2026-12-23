"""Money that comes in and goes back. The provider's signed message decides whether something was
paid; what a browser says decides nothing (ADR-072)."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Mapping
from typing import Any

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core import audit
from app.core.config import settings
from app.core.errors import BadRequest, CloudPilotError, Conflict, NotFound, ServiceUnavailable
from app.core.permissions import require
from app.integrations.payments import Buyer, Message, PaymentProvider
from app.models import (
    BillingAccount,
    Invoice,
    InvoiceLine,
    Payment,
    PaymentEvent,
    PriceVersion,
    Refund,
    User,
)
from app.modules.billing import clock, invoices
from app.modules.billing.catalog import prices_of
from app.modules.billing.prices import money

logger = logging.getLogger("cloudpilot.billing")


def invoice_for(db: Session, invoice_id: uuid.UUID, user: User, *, lock: bool = False) -> Invoice:
    invoice = db.get(Invoice, invoice_id, with_for_update=lock or None, populate_existing=lock)
    if invoice is None:
        raise NotFound("Invoice not found.")
    require(db, user, invoice.team_id, "billing")
    return invoice


def can_pay_online(provider: PaymentProvider | None, invoice: Invoice) -> bool:
    return (
        provider is not None and invoice.status == "OPEN" and provider.currency == invoice.currency
    )


def start(
    db: Session,
    invoice_id: uuid.UUID,
    user: User,
    provider: PaymentProvider | None,
    request: Request | None = None,
) -> str:
    """The address of a page of the payment provider where this invoice can be paid."""
    invoice = invoice_for(db, invoice_id, user, lock=True)
    if invoice.status != "OPEN":
        raise Conflict("This invoice does not wait for a payment.")
    if provider is None or not can_pay_online(provider, invoice):
        raise ServiceUnavailable("This invoice cannot be paid online. Pay it by bank transfer.")
    account = db.get(BillingAccount, invoice.team_id)
    if account is None or not account.phone:
        raise BadRequest(
            "The payment page asks for a phone number. Add one to your billing details first."
        )
    if not user.email:
        raise BadRequest("The payment page needs an e-mail address, and your account has none.")
    payment_id = uuid.uuid4()
    first, _, rest = (account.name or user.name or user.email).strip().partition(" ")
    name = invoices.name_of(invoice.number)
    page = provider.open_page(
        # a name for this attempt: each one needs another
        reference=f"{name}-{payment_id.hex[:8]}",
        amount=invoice.total,
        text=f"CloudPilot {name}",
        buyer=Buyer(first[:50], (rest or first)[:50], user.email, account.phone),
        back=f"{settings.api_url}/payments/{provider.name}/back",
        tell=f"{settings.api_url}/webhooks/payments/{provider.name}",
    )
    db.add(
        Payment(
            id=payment_id,
            team_id=invoice.team_id,
            invoice_id=invoice.id,
            provider=provider.name,
            provider_order=page.order,
            amount=invoice.total,
            currency=invoice.currency,
            started_by=user.id,
        )
    )
    audit.record(
        db,
        team_id=invoice.team_id,
        action="PAYMENT_STARTED",
        target_type="invoice",
        target_id=invoice.id,
        actor_user_id=user.id,
        request=audit.request_info(request),
        details={"invoice": name},
    )
    db.commit()
    return page.url


def take(
    db: Session, provider: PaymentProvider, sent: Mapping[str, Any], signature: str
) -> Payment | None:
    """A message of the provider, from its server or through the customer's browser. The same one
    twice changes nothing. Raises when the signature is not the provider's."""
    message = provider.read(sent, signature)
    payment = db.scalar(
        select(Payment)
        .where(Payment.provider == provider.name, Payment.provider_order == message.order)
        .with_for_update()
    )
    outcome = _outcome(payment, message)
    new = db.scalar(
        insert(PaymentEvent)
        .values(
            id=uuid.uuid4(),
            provider=provider.name,
            event_key=message.key,
            payment_id=payment.id if payment else None,
            outcome=outcome,
            facts=message.facts,
        )
        .on_conflict_do_nothing(constraint="uq_payment_events_provider")
        .returning(PaymentEvent.id)
    )
    if new is not None and payment is not None:
        if outcome == "paid" and payment.status != "PAID":
            payment.provider_transaction = message.transaction
            invoices.settle(db, payment, clock.now())
        elif outcome == "failed" and payment.status == "STARTED":
            payment.status, payment.settled_at = "FAILED", clock.now()
    if outcome in {"unknown", "mismatch"}:
        # staff see it in the console: money may have arrived that belongs to nothing
        logger.warning(
            "payment_message_without_match", extra={"context": {"key": message.key, "is": outcome}}
        )
    db.commit()
    return payment


def _outcome(payment: Payment | None, message: Message) -> str:
    if payment is None:
        return "unknown"
    same = message.amount == payment.amount and message.currency == payment.currency
    if message.outcome == "paid" and not same:
        return "mismatch"
    return message.outcome


# ───────────────────────── by bank ─────────────────────────
def note_transfer(db: Session, invoice: Invoice, reference: str) -> None:
    """Staff saw the money on the bank account. The caller checked who may, and commits."""
    if invoice.status != "OPEN":
        raise Conflict("This invoice does not wait for a payment.")
    there = db.scalar(
        select(Payment.id).where(Payment.provider == "bank", Payment.provider_order == reference)
    )
    if there is not None:
        raise Conflict("This transfer was noted already.")
    payment = Payment(
        id=uuid.uuid4(),
        team_id=invoice.team_id,
        invoice_id=invoice.id,
        provider="bank",
        provider_order=reference,
        amount=invoice.total,
        currency=invoice.currency,
    )
    db.add(payment)
    db.flush()
    invoices.settle(db, payment, clock.now())


# ───────────────────────── back ─────────────────────────
def send_refunds(db: Session, provider: PaymentProvider | None) -> int:
    """Everything staff agreed to give back. A worker does it. One that this process does not
    finish stays SENDING: whether the money went, only the provider's own page can say."""
    if provider is None:
        return 0
    done = 0
    while True:
        refund = db.scalar(
            select(Refund)
            .where(Refund.status == "WAITING")
            .order_by(Refund.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if refund is None:
            db.rollback()
            return done
        payment = db.get_one(Payment, refund.payment_id)
        if not _enough_people(db, refund, payment):
            refund.status, refund.error = "FAILED", "A second person did not agree to this."
            db.commit()
            continue
        refund.status = "SENDING"
        db.commit()
        try:
            refund.provider_transaction = provider.refund(
                payment.provider_transaction or "", refund.amount
            )
            refund.status, refund.done_at = "DONE", clock.now()
        except CloudPilotError as exc:
            refund.status, refund.error = "FAILED", exc.message[:300]
        else:
            audit.record(
                db,
                team_id=payment.team_id,
                action="REFUND_SENT",
                target_type="payment",
                target_id=payment.id,
                details={"amount": money(refund.amount, payment.currency)},
            )
        db.commit()
        done += 1


def _enough_people(db: Session, refund: Refund, payment: Payment) -> bool:
    """The console asked for a second person already. This process sends the money, so it looks
    again: a mistake over there sends no more than one person may give."""
    if refund.agreed_by is not None and refund.agreed_by != refund.asked_by:
        return True
    of_payment = db.scalar(
        select(func.coalesce(func.sum(Refund.amount), 0)).where(
            Refund.payment_id == payment.id, Refund.status != "FAILED"
        )
    )
    prices = db.scalar(
        select(PriceVersion)
        .join(InvoiceLine, InvoiceLine.price_version_id == PriceVersion.id)
        .where(InvoiceLine.invoice_id == payment.invoice_id)
        .limit(1)
    )
    rate = prices_of(prices).usd_rate if prices else 1
    return (of_payment or 0) / rate <= settings.billing_alone_up_to_usd
