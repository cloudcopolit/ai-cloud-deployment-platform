from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, field_validator

from app.modules.billing.prices import Prices

# exact inside, a plain number for whoever reads the answer
Amount = Annotated[Decimal, PlainSerializer(float, return_type=float, when_used="json")]


class ShareStep(BaseModel):
    up_to_usd: Amount | None
    percent: Amount


class PricesRead(BaseModel):
    project: Amount
    projects_at_least: int
    environments_included: int
    environment: Amount
    server: Amount
    aws_share: list[ShareStep]
    aws_share_limit: Amount | None
    ai_runs_included: int
    ai_run: Amount

    @classmethod
    def of(cls, prices: Prices) -> "PricesRead":
        return cls.model_validate(prices.model_dump(exclude={"usd_rate"}))


class PlanLimits(BaseModel):
    """None: as many as you want."""

    max_projects: int | None = None
    max_environments: int | None = None  # of each project
    production: bool = True


class PlanOffer(BaseModel):
    code: str
    name: str
    price_version_id: UUID
    currency: str
    prices: PricesRead
    limits: PlanLimits
    current: bool
    # what a whole month would come to with what the team uses today; None: nothing to count yet
    a_month_like_today: Amount | None = None


class LineRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    kind: str
    project_id: UUID | None = None
    project: str | None = None
    text: str
    how: str
    amount: Amount


class PublicPlan(BaseModel):
    """A plan as somebody without an account sees it."""

    code: str
    name: str
    currency: str
    prices: PricesRead
    limits: PlanLimits


class PublicPlans(BaseModel):
    enabled: bool  # false: these are the prices we plan, and nothing is charged yet
    plans: list[PublicPlan]


class Usage(BaseModel):
    """What somebody would run, for an estimate."""

    model_config = ConfigDict(extra="forbid")

    projects: int = Field(1, ge=1, le=200)
    environments: int = Field(2, ge=1, le=20)  # in each project
    aws_usd: Decimal = Field(Decimal(0), ge=0, le=1_000_000)  # a month, of all of them together
    servers: int = Field(0, ge=0, le=200)


class PlanEstimate(BaseModel):
    code: str
    name: str
    currency: str
    lines: list[LineRead]
    total: Amount
    fits: bool  # whether the plan holds this much


class PlanChoice(BaseModel):
    """The version the person saw, so that nobody agrees to a price that changed meanwhile."""

    model_config = ConfigDict(extra="forbid")

    price_version_id: UUID


class MonthRead(BaseModel):
    """What this month comes to until now."""

    first: date
    last: date
    lines: list[LineRead]
    total: Amount
    currency: str


class RunsRead(BaseModel):
    made: int
    included: int | None


class SpendRead(BaseModel):
    """What everything CloudPilot looks after costs at AWS this month, in dollars."""

    so_far: Amount
    expected: Amount


class ProjectCost(BaseModel):
    project_id: UUID
    project: str
    client_id: UUID | None
    client: str | None
    usd: Amount


class CostMonth(BaseModel):
    """What AWS cost in one month, project by project. The month that goes on: until today."""

    first: date
    projects: list[ProjectCost]


class CostAccount(BaseModel):
    """An AWS account, and whether CloudPilot reads there what its resources really cost."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    aws_account_id: str
    reads_costs: bool
    costs_read_at: datetime | None
    costs_error: str | None


class BillingDetails(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True, str_strip_whitespace=True)

    name: str | None = Field(None, max_length=200)
    address: str | None = Field(None, max_length=500)
    tax_id: str | None = Field(None, max_length=64)
    phone: str | None = Field(None, max_length=32, pattern=r"^\+?[0-9 ()-]{6,}$")

    @field_validator("name", "address", "tax_id", "phone", mode="before")
    @classmethod
    def _nothing_is_none(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value


class SpendingLimits(BaseModel):
    model_config = ConfigDict(extra="forbid")

    extra_ai_runs: int = Field(0, ge=0, le=10_000)  # a month, paid one by one
    budget_usd: Decimal | None = Field(None, gt=0, le=1_000_000)
    budget_stops: bool = False  # a plan that goes above it cannot be approved


class SpendingLimitsRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    extra_ai_runs: int = 0
    budget_usd: Amount | None = None
    budget_stops: bool = False


class InvoiceSummary(BaseModel):
    id: UUID
    name: str
    period_start: date
    period_end: date
    total: Amount
    currency: str
    status: Literal["OPEN", "PAID", "VOID"]
    issued_at: datetime
    due_at: datetime
    late: bool
    paid_at: datetime | None


class PaymentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    provider: str
    amount: Amount
    status: Literal["STARTED", "PAID", "FAILED"]
    created_at: datetime
    settled_at: datetime | None
    refunded: Amount = Decimal(0)


class Buyer(BaseModel):
    name: str
    address: str | None = None
    tax_id: str | None = None


class InvoiceRead(InvoiceSummary):
    team_id: UUID
    plan_name: str
    lines: list[LineRead]
    subtotal: Amount
    credit: Amount
    tax_percent: Amount
    tax: Amount
    seller: str
    buyer: Buyer
    void_reason: str | None
    payments: list[PaymentRead]
    can_pay_online: bool
    bank_details: str | None


class PaymentPage(BaseModel):
    url: str


class BillingRead(BaseModel):
    enabled: bool  # false: CloudPilot sells nothing here yet
    may_change: bool
    plan: str | None  # its code
    plan_name: str | None
    plans: list[PlanOffer]
    month: MonthRead | None
    runs: RunsRead
    spend: SpendRead
    details: BillingDetails
    limits: SpendingLimitsRead
    credit: Amount
    unpaid_since: datetime | None
    invoices: list[InvoiceSummary]
    accounts: list[CostAccount]


class ReadCosts(BaseModel):
    model_config = ConfigDict(extra="forbid")

    on: bool
