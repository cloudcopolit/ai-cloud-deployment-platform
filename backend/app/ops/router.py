"""Routes of the operations console. HTTP only; every service asks for the permission it needs."""

import secrets
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Query, Request, Response, status
from fastapi.responses import RedirectResponse

from app.core.config import settings
from app.core.dependencies import DbSession
from app.core.ratelimit import client_ip
from app.core.switches import Part
from app.ops import (
    announcements,
    billing,
    changes,
    customers,
    github_org,
    platform,
    staff,
    switches,
    work,
)
from app.ops.schemas import (
    AiRead,
    AnnouncementMake,
    AnnouncementRow,
    AnnouncementSay,
    BillingOverview,
    ChangeRead,
    CreditGive,
    CustomerBilling,
    CustomerPage,
    CustomerRead,
    Decision,
    LimitSet,
    LogCheck,
    Me,
    MoreTime,
    Outcome,
    Overview,
    PricesPropose,
    PriceVersionRead,
    Reasoned,
    RefundAsk,
    ServerRow,
    StaffAdd,
    StaffChangeRole,
    StaffLog,
    StaffRead,
    SwitchRead,
    SwitchSet,
    TransferNote,
    VisitStarted,
    WorkKind,
    WorkRead,
    WorkRow,
    WorkState,
)
from app.ops.session import COOKIE, Staff, sign_in, sign_out
from app.ops.settings import ops_settings

router = APIRouter(prefix="/ops/v1")
STATE_COOKIE = "ops_state"
Before = Annotated[str | None, Query(max_length=100)]


# ───────────────────────── signing in ─────────────────────────
def _keep(response: Response, name: str, value: str, max_age: int, *, strict: bool) -> None:
    response.set_cookie(
        name,
        value,
        max_age=max_age,
        httponly=True,
        # GitHub sends people back from another site, so the state has to survive that
        samesite="strict" if strict else "lax",
        secure=settings.environment != "development",
        path="/",
    )


@router.get("/auth/login", tags=["auth"])
def login() -> RedirectResponse:
    state = secrets.token_urlsafe(32)
    response = RedirectResponse(github_org.authorize_url(state))
    _keep(response, STATE_COOKIE, state, 600, strict=False)
    return response


@router.get("/auth/callback", tags=["auth"])
def callback(
    request: Request, db: DbSession, code: str | None = None, state: str | None = None
) -> RedirectResponse:
    kept = request.cookies.get(STATE_COOKIE)
    try:
        if not code or not state or not kept or not secrets.compare_digest(state, kept):
            raise github_org.Refused("github_failed")
        key = sign_in(db, github_org.identify(code), client_ip(request))
    except github_org.Refused as refused:
        response = RedirectResponse(f"{ops_settings.url}/login?error={refused.code}", 302)
    else:
        response = RedirectResponse(f"{ops_settings.url}/", 302)
        _keep(response, COOKIE, key, ops_settings.session_hours * 3600, strict=True)
    response.delete_cookie(STATE_COOKIE)
    return response


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT, tags=["auth"])
def logout(request: Request, response: Response, db: DbSession) -> None:
    sign_out(db, request)
    response.delete_cookie(COOKIE)


@router.get("/me", tags=["auth"])
def me(person: Staff) -> Me:
    return staff.me(person)


# ───────────────────────── platform ─────────────────────────
@router.get("/overview", tags=["platform"])
def overview(db: DbSession, person: Staff) -> Overview:
    return platform.overview(db, person)


@router.get("/servers", tags=["platform"])
def servers(db: DbSession, person: Staff) -> list[ServerRow]:
    return platform.servers(db, person)


@router.get("/ai", tags=["platform"])
def ai(db: DbSession, person: Staff, days: Annotated[int, Query(ge=1, le=90)] = 30) -> AiRead:
    return platform.ai(db, person, days)


@router.get("/switches", tags=["platform"])
def list_switches(db: DbSession, person: Staff) -> list[SwitchRead]:
    return switches.list_switches(db, person)


@router.put("/switches/{key}", status_code=status.HTTP_204_NO_CONTENT, tags=["platform"])
def set_switch(key: Part, data: SwitchSet, db: DbSession, person: Staff) -> None:
    switches.set_switch(db, person, key, data)


@router.get("/announcements", tags=["platform"])
def list_announcements(db: DbSession, person: Staff) -> list[AnnouncementRow]:
    return announcements.list_all(db, person)


@router.post("/announcements", status_code=status.HTTP_204_NO_CONTENT, tags=["platform"])
def announce(data: AnnouncementMake, db: DbSession, person: Staff) -> None:
    announcements.make(db, person, data)


@router.post(
    "/announcements/{announcement_id}/say",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["platform"],
)
def say_more(announcement_id: UUID, data: AnnouncementSay, db: DbSession, person: Staff) -> None:
    announcements.say(db, person, announcement_id, data)


# ───────────────────────── customers ─────────────────────────
@router.get("/customers", tags=["customers"])
def find_customers(
    db: DbSession,
    person: Staff,
    search: Annotated[str | None, Query(max_length=100)] = None,
    before: Before = None,
) -> CustomerPage:
    return customers.find(db, person, search=search, before=before)


@router.get("/customers/{team_id}", tags=["customers"])
def read_customer(team_id: UUID, db: DbSession, person: Staff) -> CustomerRead:
    return customers.read(db, person, team_id)


@router.post(
    "/customers/{team_id}/limits", status_code=status.HTTP_204_NO_CONTENT, tags=["customers"]
)
def set_limit(team_id: UUID, data: LimitSet, db: DbSession, person: Staff) -> None:
    customers.set_limit(db, person, team_id, data)


@router.post(
    "/customers/{team_id}/limits/{key}/end",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["customers"],
)
def end_limit(team_id: UUID, key: str, data: Reasoned, db: DbSession, person: Staff) -> None:
    customers.end_limit(db, person, team_id, key, data.reason)


@router.post("/customers/{team_id}/visit", tags=["customers"])
def visit_customer(team_id: UUID, data: Reasoned, db: DbSession, person: Staff) -> VisitStarted:
    return customers.visit(db, person, team_id, data.reason)


@router.post("/customers/{team_id}/pause", tags=["customers"])
def pause(team_id: UUID, data: Reasoned, db: DbSession, person: Staff) -> Outcome:
    return staff.pause(db, person, team_id, data.reason)


@router.post(
    "/customers/{team_id}/resume", status_code=status.HTTP_204_NO_CONTENT, tags=["customers"]
)
def resume(team_id: UUID, data: Reasoned, db: DbSession, person: Staff) -> None:
    customers.resume(db, person, team_id, data.reason)


# ───────────────────────── work ─────────────────────────
@router.get("/work", tags=["work"])
def list_work(
    db: DbSession,
    person: Staff,
    kind: WorkKind | None = None,
    state: WorkState | None = None,
    team_id: UUID | None = None,
) -> list[WorkRow]:
    return work.list_work(db, person, kind=kind, state=state, team_id=team_id)


@router.get("/work/{kind}/{work_id}", tags=["work"])
def read_work(kind: WorkKind, work_id: UUID, db: DbSession, person: Staff) -> WorkRead:
    return work.read(db, person, kind, work_id)


@router.post("/work/{kind}/{work_id}/stop", status_code=status.HTTP_204_NO_CONTENT, tags=["work"])
def stop_work(kind: WorkKind, work_id: UUID, data: Reasoned, db: DbSession, person: Staff) -> None:
    work.stop(db, person, kind, work_id, data.reason)


@router.post("/work/{kind}/{work_id}/retry", status_code=status.HTTP_204_NO_CONTENT, tags=["work"])
def retry_work(kind: WorkKind, work_id: UUID, data: Reasoned, db: DbSession, person: Staff) -> None:
    work.retry(db, person, kind, work_id, data.reason)


# ───────────────────────── billing ─────────────────────────
@router.get("/billing", tags=["billing"])
def billing_overview(db: DbSession, person: Staff) -> BillingOverview:
    return billing.overview(db, person)


@router.get("/customers/{team_id}/billing", tags=["billing"])
def customer_billing(team_id: UUID, db: DbSession, person: Staff) -> CustomerBilling:
    return billing.of_customer(db, person, team_id)


@router.post("/customers/{team_id}/credit", tags=["billing"])
def give_credit(team_id: UUID, data: CreditGive, db: DbSession, person: Staff) -> Outcome:
    return billing.give_credit(db, person, team_id, data)


@router.post("/payments/{payment_id}/refund", tags=["billing"])
def ask_refund(payment_id: UUID, data: RefundAsk, db: DbSession, person: Staff) -> Outcome:
    return billing.ask_refund(db, person, payment_id, data)


@router.post("/invoices/{invoice_id}/transfer", tags=["billing"])
def note_transfer(invoice_id: UUID, data: TransferNote, db: DbSession, person: Staff) -> Outcome:
    return billing.note_transfer(db, person, invoice_id, data)


@router.post("/invoices/{invoice_id}/take-back", tags=["billing"])
def take_back(invoice_id: UUID, data: Reasoned, db: DbSession, person: Staff) -> Outcome:
    return billing.take_back(db, person, invoice_id, data.reason)


@router.post(
    "/invoices/{invoice_id}/more-time", status_code=status.HTTP_204_NO_CONTENT, tags=["billing"]
)
def more_time(invoice_id: UUID, data: MoreTime, db: DbSession, person: Staff) -> None:
    billing.more_time(db, person, invoice_id, data)


@router.get("/prices", tags=["billing"])
def list_prices(db: DbSession, person: Staff) -> list[PriceVersionRead]:
    return billing.list_prices(db, person)


@router.post("/prices", tags=["billing"])
def propose_prices(data: PricesPropose, db: DbSession, person: Staff) -> Outcome:
    return billing.propose_prices(db, person, data)


# ───────────────────────── staff ─────────────────────────
@router.get("/staff", tags=["staff"])
def list_staff(db: DbSession, person: Staff) -> list[StaffRead]:
    return staff.list_staff(db, person)


@router.post("/staff", tags=["staff"])
def add_staff(data: StaffAdd, db: DbSession, person: Staff) -> Outcome:
    return staff.add(db, person, data)


@router.post("/staff/{staff_id}/role", tags=["staff"])
def change_role(staff_id: UUID, data: StaffChangeRole, db: DbSession, person: Staff) -> Outcome:
    return staff.change_role(db, person, staff_id, data)


@router.post("/staff/{staff_id}/remove", status_code=status.HTTP_204_NO_CONTENT, tags=["staff"])
def remove_staff(
    staff_id: UUID, data: Annotated[Reasoned, Body()], db: DbSession, person: Staff
) -> None:
    staff.remove(db, person, staff_id, data.reason)


@router.get("/changes", tags=["staff"])
def list_changes(db: DbSession, person: Staff) -> list[ChangeRead]:
    return changes.list_changes(db, person)


@router.post(
    "/changes/{change_id}/decision", status_code=status.HTTP_204_NO_CONTENT, tags=["staff"]
)
def decide(change_id: UUID, data: Decision, db: DbSession, person: Staff) -> None:
    changes.decide(db, person, change_id, data.agree)


@router.get("/log", tags=["staff"])
def read_log(
    db: DbSession, person: Staff, team_id: UUID | None = None, before: Before = None
) -> StaffLog:
    return staff.read_log(db, person, team_id=team_id, before=before)


@router.get("/log/check", tags=["staff"])
def check_log(db: DbSession, person: Staff) -> LogCheck:
    return staff.check_log(db, person)
