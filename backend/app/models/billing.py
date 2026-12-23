"""What a team owes and why (ADR-071). Money is NUMERIC with cents; a row of money is never
changed into another amount and never deleted."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.type import UUIDPrimaryKeyMixin


class PriceVersion(UUIDPrimaryKeyMixin, Base):
    """The prices of a plan from a day on. A team keeps the version it chose, so a new price never
    changes what somebody pays already."""

    __tablename__ = "price_versions"
    __table_args__ = (
        UniqueConstraint("plan_id", "number"),
        CheckConstraint(
            "status IN ('PROPOSED','LIVE','RETIRED','REFUSED')", name="ck_price_versions_status"
        ),
        Index(
            "uq_price_versions_live",
            "plan_id",
            "currency",
            unique=True,
            postgresql_where=text("status = 'LIVE'"),
        ),
    )

    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plans.id", ondelete="RESTRICT"))
    number: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="USD", server_default="USD")
    prices: Mapped[dict[str, Any]] = mapped_column(JSONB)  # app.modules.billing.prices.Prices
    status: Mapped[str] = mapped_column(String(10), default="PROPOSED", server_default="PROPOSED")
    note: Mapped[str] = mapped_column(Text)
    # nobody of the staff: it came with the software
    made_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("staff_users.id", ondelete="RESTRICT")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class BillingAccount(Base):
    """Who the invoices of a team are for, and the limits the team set itself."""

    __tablename__ = "billing_accounts"
    __table_args__ = (
        CheckConstraint("extra_ai_runs >= 0", name="ck_billing_accounts_extra_ai_runs"),
        CheckConstraint("budget_usd > 0", name="ck_billing_accounts_budget"),
    )

    team_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("teams.id", ondelete="RESTRICT"), primary_key=True
    )
    name: Mapped[str | None] = mapped_column(String(200))  # of a company or a person
    address: Mapped[str | None] = mapped_column(String(500))
    tax_id: Mapped[str | None] = mapped_column(String(64))
    phone: Mapped[str | None] = mapped_column(String(32))  # payment providers ask for one
    # how many runs with a model beyond the plan's the team pays for in a month
    extra_ai_runs: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # what everything together may cost at AWS in a month
    budget_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    budget_stops: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    budget_told: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # percent
    budget_told_on: Mapped[date | None] = mapped_column(Date)  # it begins again every month
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class UsageDay(UUIDPrimaryKeyMixin, Base):
    """What a team used on one day (UTC). An invoice is made from these rows and can be made again
    from them."""

    __tablename__ = "usage_days"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('ENVIRONMENT','COPY','SERVER','AI_RUNS')", name="ck_usage_days_kind"
        ),
        CheckConstraint("quantity >= 0", name="ck_usage_days_quantity"),
        UniqueConstraint(
            "team_id",
            "day",
            "kind",
            "environment_id",
            "server_id",
            name="uq_usage_days_subject",
            postgresql_nulls_not_distinct=True,
        ),
    )

    team_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teams.id", ondelete="RESTRICT"))
    day: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(12))
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("projects.id", ondelete="RESTRICT")
    )
    environment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("environments.id", ondelete="RESTRICT")
    )
    server_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("servers.id", ondelete="RESTRICT")
    )
    label: Mapped[str] = mapped_column(String(300))  # its name on that day
    # ENVIRONMENT, and COPY for a pull request: what it cost at AWS that day, in dollars.
    # AI_RUNS: runs of that day. SERVER: 1
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 4))
    # where the dollars come from: 'plan' (what the plan said) or 'aws' (what AWS counted)
    basis: Mapped[str | None] = mapped_column(String(8))


class Invoice(UUIDPrimaryKeyMixin, Base):
    """One month of one team. What it says never changes; only whether it is paid does."""

    __tablename__ = "invoices"
    __table_args__ = (
        CheckConstraint("status IN ('OPEN','PAID','VOID')", name="ck_invoices_status"),
        CheckConstraint("total >= 0", name="ck_invoices_total"),
        Index(
            "uq_invoices_team_id_period",
            "team_id",
            "period_start",
            unique=True,
            postgresql_where=text("status <> 'VOID'"),
        ),
        Index("ix_invoices_open", "due_at", postgresql_where=text("status = 'OPEN'")),
    )

    number: Mapped[int] = mapped_column(Integer, unique=True)  # without gaps
    team_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("teams.id", ondelete="RESTRICT"), index=True
    )
    plan_name: Mapped[str] = mapped_column(String(100))
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)  # the last day of it
    currency: Mapped[str] = mapped_column(String(3))
    subtotal: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    credit: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    tax_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    tax: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    total: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    seller: Mapped[str] = mapped_column(Text)  # who we were that day
    buyer: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(8), default="OPEN", server_default="OPEN")
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    told_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    void_reason: Mapped[str | None] = mapped_column(Text)


class InvoiceLine(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "invoice_lines"
    __table_args__ = (UniqueConstraint("invoice_id", "position"),)

    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id", ondelete="RESTRICT"))
    position: Mapped[int] = mapped_column(Integer)
    price_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("price_versions.id", ondelete="RESTRICT")
    )
    kind: Mapped[str] = mapped_column(String(16))
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("projects.id", ondelete="RESTRICT")
    )
    project: Mapped[str | None] = mapped_column(String(300))
    text: Mapped[str] = mapped_column(String(400))
    how: Mapped[str] = mapped_column(String(400))  # the calculation, in words
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))


class Credit(UUIDPrimaryKeyMixin, Base):
    """Money a team has with us: given by staff, used by an invoice (negative)."""

    __tablename__ = "credits"
    __table_args__ = (CheckConstraint("amount <> 0", name="ck_credits_amount"),)

    team_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("teams.id", ondelete="RESTRICT"), index=True
    )
    currency: Mapped[str] = mapped_column(String(3))
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    reason: Mapped[str] = mapped_column(Text)
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("invoices.id", ondelete="RESTRICT")
    )
    given_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("staff_users.id", ondelete="RESTRICT")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Payment(UUIDPrimaryKeyMixin, Base):
    """One attempt to pay an invoice, on the page of a payment provider or by bank transfer."""

    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint("status IN ('STARTED','PAID','FAILED')", name="ck_payments_status"),
        CheckConstraint("amount > 0", name="ck_payments_amount"),
        UniqueConstraint("provider", "provider_order"),
    )

    team_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("teams.id", ondelete="RESTRICT"), index=True
    )
    invoice_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("invoices.id", ondelete="RESTRICT"), index=True
    )
    provider: Mapped[str] = mapped_column(String(16))  # paymob | bank
    provider_order: Mapped[str] = mapped_column(String(64))  # its name for this attempt
    provider_transaction: Mapped[str | None] = mapped_column(String(64))
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3))
    status: Mapped[str] = mapped_column(String(8), default="STARTED", server_default="STARTED")
    started_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PaymentEvent(UUIDPrimaryKeyMixin, Base):
    """A message of a payment provider whose signature was right, once. Only the fields that the
    signature covers and that name no card."""

    __tablename__ = "payment_events"
    __table_args__ = (UniqueConstraint("provider", "event_key"),)

    provider: Mapped[str] = mapped_column(String(16))
    event_key: Mapped[str] = mapped_column(String(128))
    payment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("payments.id", ondelete="RESTRICT"), index=True
    )
    # paid | failed | pending | refund | unknown (no such payment) | mismatch (another amount)
    outcome: Mapped[str] = mapped_column(String(16))
    facts: Mapped[dict[str, Any]] = mapped_column(JSONB)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )


class Refund(UUIDPrimaryKeyMixin, Base):
    """Money that goes back. Staff ask for it, above a limit two of them, and a worker sends it."""

    __tablename__ = "refunds"
    __table_args__ = (
        CheckConstraint(
            "status IN ('WAITING','SENDING','DONE','FAILED')", name="ck_refunds_status"
        ),
        CheckConstraint("amount > 0", name="ck_refunds_amount"),
    )

    payment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("payments.id", ondelete="RESTRICT"), index=True
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(8), default="WAITING", server_default="WAITING")
    asked_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("staff_users.id", ondelete="RESTRICT"))
    agreed_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("staff_users.id", ondelete="RESTRICT")
    )
    provider_transaction: Mapped[str | None] = mapped_column(String(64))
    error: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
