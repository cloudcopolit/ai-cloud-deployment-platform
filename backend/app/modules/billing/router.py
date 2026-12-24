from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import RedirectResponse

from app.core.config import settings
from app.core.dependencies import DbSession
from app.core.errors import CloudPilotError, NotFound
from app.integrations.payments import PaymentProvider, get_payment_provider
from app.modules.auth.dependencies import CurrentUser, SignedInPerson
from app.modules.billing import invoices, payments, public, service
from app.modules.billing.schemas import (
    BillingDetails,
    BillingRead,
    CostAccount,
    CostMonth,
    InvoiceRead,
    PaymentPage,
    PlanChoice,
    PlanEstimate,
    PublicPlans,
    ReadCosts,
    SpendingLimits,
    Usage,
)

router = APIRouter(tags=["billing"])
Provider = Annotated[PaymentProvider | None, Depends(get_payment_provider)]


@router.get("/plans", response_model=PublicPlans)
def list_plans(db: DbSession) -> PublicPlans:
    """What CloudPilot costs. Open to everybody."""
    return public.plans(db)


@router.get("/plans/estimate", response_model=list[PlanEstimate])
def estimate(usage: Annotated[Usage, Query()], db: DbSession) -> list[PlanEstimate]:
    """A whole month with this much, in every plan, counted like an invoice."""
    return public.estimate(db, usage)


@router.get("/teams/{team_id}/billing", response_model=BillingRead)
def read_billing(team_id: UUID, db: DbSession, user: CurrentUser) -> BillingRead:
    """The plan, this month until now, the limits the team set, and its invoices."""
    return service.read(db, team_id, user)


@router.get("/teams/{team_id}/costs")
def read_costs_by_month(
    team_id: UUID,
    db: DbSession,
    user: CurrentUser,
    months: Annotated[int, Query(ge=1, le=24)] = 6,
) -> list[CostMonth]:
    """What AWS cost month by month, project by project, in dollars."""
    return service.costs(db, team_id, user, months)


@router.put("/teams/{team_id}/plan", response_model=BillingRead)
def choose_plan(
    team_id: UUID, data: PlanChoice, db: DbSession, user: SignedInPerson, request: Request
) -> BillingRead:
    """From today on. It is refused while more runs than the plan holds: nothing that runs is ever
    stopped by a plan."""
    service.choose_plan(db, team_id, user, data.price_version_id, request)
    return service.read(db, team_id, user)


@router.put("/teams/{team_id}/billing/details", response_model=BillingRead)
def set_details(
    team_id: UUID, data: BillingDetails, db: DbSession, user: SignedInPerson, request: Request
) -> BillingRead:
    service.set_details(db, team_id, user, data, request)
    return service.read(db, team_id, user)


@router.put("/teams/{team_id}/billing/limits", response_model=BillingRead)
def set_limits(
    team_id: UUID, data: SpendingLimits, db: DbSession, user: SignedInPerson, request: Request
) -> BillingRead:
    service.set_limits(db, team_id, user, data, request)
    return service.read(db, team_id, user)


@router.put("/aws-accounts/{account_id}/costs", response_model=CostAccount)
def read_costs(
    account_id: UUID, data: ReadCosts, db: DbSession, user: SignedInPerson, request: Request
) -> CostAccount:
    return service.read_costs(db, account_id, user, data.on, request)


@router.get("/invoices/{invoice_id}", response_model=InvoiceRead)
def read_invoice(
    invoice_id: UUID, db: DbSession, user: CurrentUser, provider: Provider
) -> InvoiceRead:
    return service.read_invoice(db, invoice_id, user, provider)


@router.post(
    "/invoices/{invoice_id}/pay", response_model=PaymentPage, status_code=status.HTTP_201_CREATED
)
def pay(
    invoice_id: UUID, db: DbSession, user: SignedInPerson, provider: Provider, request: Request
) -> PaymentPage:
    """The address of the payment provider's page for this invoice."""
    return PaymentPage(url=payments.start(db, invoice_id, user, provider, request))


# ───────────────────────── the payment provider ─────────────────────────
def _provider(name: str, provider: PaymentProvider | None) -> PaymentProvider:
    if provider is None or provider.name != name:
        raise NotFound("Not found.")
    return provider


@router.post("/webhooks/payments/{name}", status_code=status.HTTP_204_NO_CONTENT)
def payment_message(
    name: str, body: dict[str, Any], db: DbSession, provider: Provider, hmac: str = ""
) -> None:
    """What came of a payment. Only a message with the provider's signature counts."""
    about = body.get("obj")
    if body.get("type") == "TRANSACTION" and isinstance(about, dict):
        payments.take(db, _provider(name, provider), about, hmac)


@router.get("/payments/{name}/back", include_in_schema=False)
def back_from_paying(
    name: str, request: Request, db: DbSession, provider: Provider
) -> RedirectResponse:
    """The customer's browser comes back with the same signed message, so an invoice is paid even
    if the provider's server could not reach us."""
    sent = dict(request.query_params)
    try:
        payment = payments.take(db, _provider(name, provider), sent, sent.get("hmac", ""))
    except CloudPilotError:
        payment = None
    page = (
        invoices.page_of(payment.team_id, payment.invoice_id)
        if payment is not None
        else f"{settings.frontend_url}/dashboard"
    )
    return RedirectResponse(page, status_code=status.HTTP_303_SEE_OTHER)
