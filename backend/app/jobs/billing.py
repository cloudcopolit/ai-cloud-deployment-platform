"""The bookkeeping, by a worker: what every team uses, invoices for months that are over, reminders,
budgets, and money that goes back."""

from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from app.core.config import settings
from app.integrations.payments import get_payment_provider
from app.modules.billing import budget, invoices, payments, usage

logger = logging.getLogger("cloudpilot.worker")
EVERY_S = 3600.0
REFUNDS_EVERY_S = 60.0


def keep_books(db: Session) -> None:
    """Every step can be done twice, and by two workers at once, with the same result."""
    usage.note(db)
    db.commit()
    budget.watch(db)
    if not settings.billing_enabled:
        return
    if made := invoices.issue_due(db):
        logger.info("invoices_issued", extra={"context": {"count": len(made)}})
    invoices.tell_and_remind(db)


def give_back(db: Session) -> None:
    payments.send_refunds(db, get_payment_provider())
