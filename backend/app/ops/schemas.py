from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.core.switches import Part
from app.modules.billing.prices import Prices
from app.modules.billing.schemas import Amount, BillingDetails, InvoiceSummary, PricesRead
from app.modules.status.schemas import AnnouncementRead
from app.modules.teams.schemas import GITHUB_LOGIN
from app.ops.permissions import StaffRole


class Reasoned(BaseModel):
    """Every change says why. The team it touches can read it."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(..., min_length=5, max_length=300)


# ───────────────────────── staff ─────────────────────────
class Me(BaseModel):
    id: UUID
    login: str
    name: str | None
    role: str
    permissions: list[str]


class StaffRead(BaseModel):
    id: UUID
    login: str
    name: str | None
    role: str
    added_by: str | None
    created_at: datetime
    signed_in_at: datetime | None


class StaffAdd(Reasoned):
    login: str = Field(..., pattern=GITHUB_LOGIN)
    role: StaffRole


class StaffChangeRole(Reasoned):
    role: StaffRole


class ChangeRead(BaseModel):
    """Something that waits for a second person, or did."""

    id: UUID
    kind: str
    text: str
    reason: str
    status: str
    asked_by: str
    decided_by: str | None
    created_at: datetime
    expires_at: datetime
    may_decide: bool


class Outcome(BaseModel):
    """What an action led to: done, or waiting for a second person."""

    done: bool
    change_id: UUID | None = None


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agree: bool


class StaffEntry(BaseModel):
    id: UUID
    created_at: datetime
    staff: str | None
    action: str
    target_type: str
    target_id: str | None
    team_id: UUID | None
    team_name: str | None
    reason: str | None
    details: dict[str, Any]


class StaffLog(BaseModel):
    entries: list[StaffEntry]
    next: str | None


class LogCheck(BaseModel):
    intact: bool
    first_changed: UUID | None


# ───────────────────────── customers ─────────────────────────
class CustomerRow(BaseModel):
    id: UUID
    name: str
    created_at: datetime
    plan: str | None
    paused: bool
    members: int
    projects: int
    live_environments: int
    last_work_at: datetime | None


class CustomerPage(BaseModel):
    customers: list[CustomerRow]
    next: str | None


class CustomerMember(BaseModel):
    name: str | None
    email: str | None
    github_login: str | None
    role: str


class CustomerLimit(BaseModel):
    key: str
    plan: int | None
    override: int | None
    until: datetime | None
    used: int | None


class CustomerConnection(BaseModel):
    kind: Literal["aws", "server", "repository"]
    name: str
    status: str
    seen_at: datetime | None


class CustomerEnvironment(BaseModel):
    id: UUID
    project: str
    name: str
    place: str | None
    status: str | None  # of its latest deployment
    monthly_usd: float | None


class CustomerRead(BaseModel):
    id: UUID
    name: str
    created_at: datetime
    plan: str | None
    paying: bool
    paused_at: datetime | None
    paused_reason: str | None
    members: list[CustomerMember]
    limits: list[CustomerLimit]
    connections: list[CustomerConnection]
    environments: list[CustomerEnvironment]
    failures: list[WorkRow]
    # until when an owner lets support look at the team's pages
    support_until: datetime | None
    ai_usd_30_days: float
    ai_calls_30_days: int


class LimitSet(Reasoned):
    key: str = Field(..., max_length=48)
    value: int = Field(..., ge=0, le=100_000)
    days: int = Field(..., ge=1, le=365)


# ───────────────────────── work ─────────────────────────
WorkKind = Literal["analysis", "deployment", "delivery"]
WorkState = Literal["waiting", "running", "failed", "done"]


class WorkRow(BaseModel):
    kind: WorkKind
    id: UUID
    team_id: UUID
    team: str
    project: str
    environment: str | None
    commit: str
    status: str
    state: WorkState
    stuck: bool
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    attempts: int | None
    process: str | None
    error_code: str | None
    error: str | None
    can_stop: bool
    can_retry: bool


class WorkStep(BaseModel):
    name: str
    status: str
    started_at: datetime | None
    completed_at: datetime | None
    error_code: str | None
    error: str | None


class WorkRead(BaseModel):
    work: WorkRow
    steps: list[WorkStep]
    repository: str
    place: str | None
    asked_by: str | None  # a person's name, or None when a rule did
    plan: dict[str, int] | None  # how many resources it adds, changes, removes
    sessions: list[str]  # names of the sessions in the customer's CloudTrail


# ───────────────────────── platform ─────────────────────────
class Queue(BaseModel):
    name: str
    waiting: int
    running: int
    stuck: int
    oldest_waiting_s: int | None


class Step(BaseModel):
    name: str
    teams: int


class Overview(BaseModel):
    teams: int
    new_teams_7_days: int
    active_teams_7_days: int
    live_environments: int
    managed_monthly_usd: float
    deployments_24h: int
    failed_24h: int
    queues: list[Queue]
    servers_online: int
    servers_offline: int
    funnel: list[Step]
    switched_off: list[str]
    sealed_at: datetime | None  # the last time the ends of all logs were put out of reach


class ServerRow(BaseModel):
    id: UUID
    team_id: UUID
    team: str
    name: str
    status: str
    online: bool
    seen_at: datetime | None
    agent_version: str | None
    old_key: bool  # orders for it are still signed with a key that is on its way out
    system: str | None


class AiUse(BaseModel):
    name: str
    calls: int
    failed: int
    input_tokens: int
    output_tokens: int
    usd: float | None  # None: no price is configured for some of it
    average_ms: int | None


class AiFailure(BaseModel):
    provider: str
    outcome: str
    calls: int
    last_at: datetime


class AiDay(BaseModel):
    day: date
    provider: str
    calls: int
    usd: float | None  # None when a call of this day has no price


class AiRead(BaseModel):
    days: int
    by_day: list[AiDay]
    total: AiUse
    by_model: list[AiUse]
    by_task: list[AiUse]
    by_team: list[AiUse]
    failures: list[AiFailure]


class SwitchRead(BaseModel):
    key: Part
    name: str
    when_off: str
    on: bool
    except_teams: list[TeamName]
    note: str | None
    changed_by: str | None
    changed_at: datetime | None


class TeamName(BaseModel):
    id: UUID
    name: str


class SwitchSet(Reasoned):
    on: bool
    # teams for which it is the other way round
    except_teams: list[UUID] = Field(default=[], max_length=200)
    note: str | None = Field(None, max_length=300)


CustomerRead.model_rebuild()
SwitchRead.model_rebuild()


# ───────────────────────── billing ─────────────────────────
class InvoiceRow(InvoiceSummary):
    team_id: UUID
    team_name: str


class PaymentRow(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    invoice_id: UUID
    provider: str
    provider_order: str
    amount: Amount
    currency: str
    status: str
    created_at: datetime
    settled_at: datetime | None
    refunded: Amount  # also what is on its way


class CreditRow(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    amount: Amount
    currency: str
    reason: str
    created_at: datetime


class RefundRow(BaseModel):
    id: UUID
    team_id: UUID
    team_name: str
    amount: Amount
    currency: str
    reason: str
    status: str
    error: str | None
    created_at: datetime


class EventRow(BaseModel):
    """A message of the payment provider that fits no payment of ours."""

    model_config = ConfigDict(from_attributes=True)

    provider: str
    outcome: str
    facts: dict[str, Any]
    received_at: datetime


class CustomerBilling(BaseModel):
    plan: str | None
    price_version: int | None
    currency: str
    this_month: Amount
    aws_so_far_usd: Amount
    aws_expected_usd: Amount
    credit: Amount
    unpaid_since: datetime | None
    details: BillingDetails
    invoices: list[InvoiceRow]
    payments: list[PaymentRow]
    credits: list[CreditRow]


class MoneyRow(BaseModel):
    currency: str
    amount: Amount


class MoneyMonth(BaseModel):
    first: date
    aws_usd: Amount
    paid: list[MoneyRow]


class BillingOverview(BaseModel):
    enabled: bool
    alone_up_to_usd: Amount
    paying_teams: int
    paid_30_days: list[MoneyRow]
    aws_30_days_usd: Amount  # what we look after
    months: list[MoneyMonth]
    open: list[InvoiceRow]
    unmatched: list[EventRow]
    refunds: list[RefundRow]


class PriceVersionRead(BaseModel):
    id: UUID
    plan: str
    plan_name: str
    number: int
    currency: str
    usd_rate: Amount  # what a dollar at AWS is in this currency
    prices: PricesRead
    status: str
    note: str
    made_by: str | None
    created_at: datetime
    published_at: datetime | None
    retired_at: datetime | None
    teams: int  # that pay it


class PricesPropose(Reasoned):
    plan: Literal["PRO", "AGENCY"]
    currency: str = Field(..., pattern=r"^[A-Z]{3}$")
    prices: Prices


class CreditGive(Reasoned):
    amount: Decimal = Field(..., gt=0, le=100_000, decimal_places=2)


class RefundAsk(Reasoned):
    amount: Decimal = Field(..., gt=0, decimal_places=2)


class TransferNote(Reasoned):
    reference: str = Field(..., min_length=3, max_length=64)  # as the bank shows it


class MoreTime(Reasoned):
    days: int = Field(..., ge=1, le=60)


# ───────────────────────── support ─────────────────────────
class VisitStarted(BaseModel):
    """An address that opens the customer's pages once, within a minute."""

    url: str


# ───────────────────────── announcements ─────────────────────────
class AnnouncementRow(AnnouncementRead):
    created_at: datetime


class PartName(BaseModel):
    key: str
    name: str


class AnnouncementList(BaseModel):
    parts: list[PartName]  # what an announcement can be about
    rows: list[AnnouncementRow]


class AnnouncementMake(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["INCIDENT", "MAINTENANCE"]
    title: str = Field(..., min_length=5, max_length=120)
    text: str = Field(..., min_length=5, max_length=1000)
    parts: list[str] = Field(default_factory=list, max_length=10)
    starts_at: AwareDatetime | None = None  # now
    ends_at: AwareDatetime | None = None


class AnnouncementSay(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(..., min_length=5, max_length=1000)
    over: bool = False
