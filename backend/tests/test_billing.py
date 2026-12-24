"""Months go by: use, invoices, payments, late ones, budgets, and the end of a team."""

import uuid
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D
from typing import Any, ClassVar

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.alerts import send
from app.core.config import settings
from app.core.errors import Unauthorized, UpstreamError
from app.core.permissions import access_to
from app.db.seed import seed_reference_data
from app.deploy import costs
from app.integrations.llm import gateway_for
from app.integrations.payments import Buyer, Message, Page, get_payment_provider
from app.jobs import billing as books
from app.jobs import farewell
from app.main import app
from app.models import (
    AiCall,
    AuditLog,
    BillingAccount,
    Credit,
    Deployment,
    Environment,
    EnvironmentVariable,
    Invoice,
    InvoiceLine,
    Notification,
    NotificationChannel,
    Payment,
    PaymentEvent,
    Plan,
    PriceVersion,
    Refund,
    RepositoryAnalysis,
    Server,
    Subscription,
    Team,
    TeamMember,
    UsageDay,
)
from app.modules.billing import clock, payments, runs, usage
from tests.deploy_world import World, build_world
from tests.factories import (
    headers_for,
    make_environment,
    make_user,
    run_queued_job_inline,
)
from tests.fakes import FakeGitHub
from tests.ops_world import Hire

DETAILS = {"name": "Nile Shop LLC", "phone": "+20 100 000 0000"}


@dataclass
class Clock:
    at: datetime = datetime(2027, 3, 1, 12, tzinfo=UTC)

    def go(self, year: int, month: int, day: int) -> None:
        self.at = datetime(year, month, day, 12, tzinfo=UTC)


@dataclass
class Provider:
    """A payment provider whose signature is the word "right"."""

    name: str = "paymob"
    currency: str = "USD"
    pages: list[dict[str, Any]] = field(default_factory=list)
    refunds: list[tuple[str, D]] = field(default_factory=list)
    refuses: bool = False

    def open_page(self, **about: Any) -> Page:
        assert isinstance(about["buyer"], Buyer)
        self.pages.append(about)
        return Page(order=f"order-{len(self.pages)}", url=f"https://pay.test/{len(self.pages)}")

    def read(self, sent: Mapping[str, Any], signature: str) -> Message:
        if signature != "right":
            raise Unauthorized("no")
        said = {"outcome": "paid", "currency": "USD", "transaction": "t1", **sent}
        said["amount"] = D(str(said["amount"]))
        key = f"{said['transaction']}:{said['outcome']}"
        return Message(**{k: v for k, v in said.items() if k != "hmac"}, key=key, facts={"a": "b"})

    def refund(self, transaction: str, amount: D) -> str:
        if self.refuses:
            raise UpstreamError("The payment provider refused the refund.")
        self.refunds.append((transaction, amount))
        return "r1"


@dataclass
class Shop:
    """A team that runs something and can pay for it."""

    world: World
    clock: Clock
    provider: Provider

    @property
    def db(self) -> Session:
        return self.world.db

    @property
    def path(self) -> str:
        return f"/teams/{self.world.team.id}"

    def ask(self, method: str, path: str, body: Any = None, status: int = 200) -> Any:
        answer = self.world.client.request(method, path, json=body, headers=self.world.h)
        assert answer.status_code == status, answer.text
        return answer.json() if answer.content else None

    def why_not(self, method: str, path: str, body: Any = None, status: int = 409) -> str:
        return str(self.ask(method, path, body, status)["error"]["message"])

    def billing(self) -> Any:
        return self.world.get(f"{self.path}/billing")

    def version(self, code: str) -> str:
        query = select(PriceVersion.id).join(Plan, Plan.id == PriceVersion.plan_id)
        return str(self.db.scalars(query.where(Plan.code == code, PriceVersion.number == 1)).one())

    def choose(self, code: str, status: int = 200) -> Any:
        body = {"price_version_id": self.version(code)}
        return self.ask("PUT", f"{self.path}/plan", body, status)

    def pro(self) -> None:
        self.ask("PUT", f"{self.path}/billing/details", DETAILS)
        self.choose("PRO")

    def live(self, first: date, last: date) -> None:
        """Every day somebody keeps the books."""
        for day in usage.days_between(first, last):
            self.clock.go(day.year, day.month, day.day)
            books.keep_books(self.db)
        self.db.expire_all()

    def invoices(self) -> list[Invoice]:
        return list(self.db.scalars(select(Invoice).order_by(Invoice.number)))

    def message(self, status: int = 204, hmac: str = "right", **sent: Any) -> None:
        """What the provider's server says."""
        body = {"type": "TRANSACTION", "obj": {**sent, "amount": str(sent["amount"])}}
        answer = self.world.client.post(f"/webhooks/payments/paymob?hmac={hmac}", json=body)
        assert answer.status_code == status, answer.text
        self.db.expire_all()


@pytest.fixture
def shop(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[Shop]:
    world = build_world(client, db_session, fake_github, monkeypatch)
    now, provider = Clock(), Provider()
    monkeypatch.setattr(clock, "now", lambda: now.at)
    monkeypatch.setattr(settings, "billing_enabled", True)
    monkeypatch.setattr(settings, "billing_seller", "CloudPilot, Cairo")
    app.dependency_overrides[get_payment_provider] = lambda: provider
    seed_reference_data(db_session)
    free = db_session.scalars(select(Plan).where(Plan.code == "FREE")).one()
    version = db_session.scalars(select(PriceVersion).where(PriceVersion.plan_id == free.id)).one()
    db_session.execute(
        update(Subscription).values(
            plan_id=free.id, price_version_id=version.id, started_at=now.at - timedelta(days=60)
        )
    )
    db_session.commit()
    yield Shop(world, now, provider)
    app.dependency_overrides.pop(get_payment_provider)


@pytest.fixture
def paid_shop(shop: Shop) -> Shop:
    """Pro since the first of March, with one application that runs."""
    shop.world.release()
    shop.pro()
    return shop


# ───────────────────────── choosing a plan ─────────────────────────
def test_choosing_a_plan(shop: Shop) -> None:
    before = shop.billing()
    assert (before["plan"], before["enabled"], before["may_change"]) == ("FREE", True, True)
    assert [offer["code"] for offer in before["plans"]] == ["FREE", "PRO", "AGENCY"]
    free, pro, _ = before["plans"]
    assert free["limits"] == {"max_projects": 1, "max_environments": 1, "production": False}
    assert (pro["prices"]["project"], pro["current"], free["current"]) == (29, False, True)
    assert pro["prices"]["aws_share"][0] == {"up_to_usd": 1000, "percent": 10}

    assert "who the invoices are for" in str(shop.choose("PRO", 400))
    shop.pro()
    after = shop.billing()
    assert (after["plan"], after["details"]["name"]) == ("PRO", "Nile Shop LLC")
    assert "already" in str(shop.choose("PRO", 409))
    assert "needs a name" in shop.why_not("PUT", f"{shop.path}/billing/details", {}, 400)
    chosen = shop.db.scalars(select(AuditLog).where(AuditLog.action == "PLAN_CHOSEN")).one()
    assert chosen.details == {"plan": "Pro", "prices": 1, "before": "Free"}


def test_prices_that_are_gone_cannot_be_chosen(shop: Shop) -> None:
    shop.ask("PUT", f"{shop.path}/billing/details", DETAILS)
    shop.db.execute(update(PriceVersion).values(status="RETIRED"))
    shop.db.commit()
    assert "not offered any more" in str(shop.choose("PRO", 409))
    # what the team has stays visible although nobody else can have it
    assert [offer["current"] for offer in shop.billing()["plans"]] == [True]


def test_nothing_can_be_chosen_while_billing_is_off(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "billing_enabled", False)
    read = shop.billing()
    assert (read["enabled"], read["plans"], read["month"]) == (False, [], None)
    shop.choose("PRO", 503)
    # and nobody meets the limits of a plan that cannot be changed
    body = {"name": "prod", "size": "production"}
    shop.ask("POST", f"/projects/{shop.world.project.id}/environments", body, 201)
    books.keep_books(shop.db)
    assert shop.invoices() == []


def test_who_sees_what_the_team_pays(shop: Shop) -> None:
    for role, sees, decides in (
        ("BILLING", 200, 200),
        ("ADMIN", 200, 403),
        ("DEVELOPER", 403, 403),
        ("VIEWER", 403, 403),
    ):
        person = make_user(shop.db, role)
        shop.db.add(TeamMember(team_id=shop.world.team.id, user_id=person.id, role=role))
        shop.db.commit()
        headers = headers_for(person)
        client = shop.world.client
        read = client.get(f"{shop.path}/billing", headers=headers)
        assert read.status_code == sees
        if sees == 200:
            assert read.json()["may_change"] is (decides == 200)
        change = client.put(f"{shop.path}/billing/details", json=DETAILS, headers=headers)
        assert change.status_code == decides
    stranger = headers_for(make_user(shop.db))
    assert shop.world.client.get(f"{shop.path}/billing", headers=stranger).status_code == 404


# ───────────────────────── a month ─────────────────────────
def test_a_month_becomes_an_invoice(paid_shop: Shop) -> None:
    shop = paid_shop
    shop.live(date(2027, 3, 1), date(2027, 3, 10))
    read = shop.billing()
    assert read["month"]["lines"][0]["how"] == "$29.00 a month, 10 of 31 days"
    monthly = read["spend"]["expected"]
    assert read["spend"]["so_far"] == pytest.approx(monthly * 10 / 31, abs=0.02)
    pro = read["plans"][1]
    assert pro["a_month_like_today"] == pytest.approx(29 + monthly / 10, abs=0.02)

    shop.live(date(2027, 3, 11), date(2027, 4, 2))
    assert shop.invoices() == []  # AWS still counts the last days
    shop.live(date(2027, 4, 3), date(2027, 4, 3))
    [invoice] = shop.invoices()
    assert (invoice.period_start, invoice.period_end) == (date(2027, 3, 1), date(2027, 3, 31))
    assert (invoice.status, invoice.due_at.date()) == ("OPEN", date(2027, 4, 17))
    assert float(invoice.total) == pytest.approx(29 + monthly / 10, abs=0.02)

    # the same days and prices give the same lines again
    lines = shop.db.scalars(
        select(InvoiceLine).where(InvoiceLine.invoice_id == invoice.id).order_by("position")
    ).all()
    [part] = usage.month(shop.db, shop.world.team.id, invoice.period_start, invoice.period_end)
    assert [(x.text, x.how, x.amount) for x in lines] == [
        (x.text, x.how, x.amount) for x in part.lines
    ]
    assert sum(line.amount for line in lines) == invoice.subtotal

    shop.live(date(2027, 4, 4), date(2027, 4, 5))
    assert len(shop.invoices()) == 1
    read = shop.world.get(f"/invoices/{invoice.id}")
    assert (read["name"], read["seller"]) == ("CP-000001", "CloudPilot, Cairo")
    assert (read["buyer"]["name"], read["can_pay_online"]) == ("Nile Shop LLC", True)
    assert [line["kind"] for line in read["lines"]] == ["PROJECT", "AWS_SHARE"]


def test_what_an_invoice_says_never_changes(paid_shop: Shop) -> None:
    shop = paid_shop
    shop.live(date(2027, 3, 31), date(2027, 4, 3))
    connection = shop.db.connection()
    for statement in (
        "UPDATE invoices SET total = 1",
        "UPDATE invoice_lines SET amount = 1",
        "DELETE FROM invoice_lines",
        "DELETE FROM invoices",
    ):
        savepoint = connection.begin_nested()
        with pytest.raises(DBAPIError, match="never changed or deleted"):
            connection.execute(text(statement))
        savepoint.rollback()


def test_a_plan_counts_from_its_day(paid_shop: Shop) -> None:
    """Free until the tenth, and back to Free on the twentieth."""
    shop = paid_shop
    shop.db.execute(
        update(Subscription)
        .where(Subscription.ended_at.is_not(None))
        .values(ended_at=datetime(2027, 3, 10, 9, tzinfo=UTC))
    )
    shop.db.execute(
        update(Subscription)
        .where(Subscription.ended_at.is_(None))
        .values(started_at=datetime(2027, 3, 10, 9, tzinfo=UTC))
    )
    shop.db.commit()
    shop.live(date(2027, 3, 1), date(2027, 3, 20))
    shop.choose("FREE")
    shop.live(date(2027, 3, 20), date(2027, 4, 3))
    [invoice] = shop.invoices()
    line = shop.db.scalars(select(InvoiceLine).where(InvoiceLine.position == 1)).one()
    assert (line.how, invoice.plan_name) == ("$29.00 a month, 10 of 31 days", "Pro")


def test_tax_and_a_bank_account(paid_shop: Shop, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "billing_tax_percent", D(14))
    monkeypatch.setattr(settings, "billing_bank_details", "IBAN EG00")
    paid_shop.live(date(2027, 3, 1), date(2027, 4, 3))
    [invoice] = paid_shop.invoices()
    assert invoice.tax == (invoice.subtotal * 14 / 100).quantize(D("0.01"))
    assert invoice.total == invoice.subtotal + invoice.tax
    assert paid_shop.world.get(f"/invoices/{invoice.id}")["bank_details"] == "IBAN EG00"


def copy_of(shop: Shop, live: Environment) -> Environment:
    """The copy for a pull request."""
    return make_environment(
        shop.db,
        shop.world.project,
        shop.world.account,
        name="pr-7",
        preview_of_id=live.id,
        preview={"number": 7},
        expires_at=shop.clock.at + timedelta(days=5),
    )


def test_servers_and_copies_in_the_books(paid_shop: Shop) -> None:
    shop, team = paid_shop, paid_shop.world.team
    live = shop.world.environment
    server = Server(team_id=team.id, name="vps-1", status="ACTIVE", public_key="a", sealing_key="b")
    shop.db.add(server)
    copy = copy_of(shop, live)
    books.keep_books(shop.db)
    kinds = shop.db.scalars(select(UsageDay.kind).order_by(UsageDay.kind)).all()
    assert kinds == ["ENVIRONMENT", "SERVER"]  # the copy runs nothing yet
    shop.db.execute(text("UPDATE deployments SET environment_id = :e"), {"e": copy.id})
    shop.db.commit()
    shop.clock.go(2027, 3, 2)
    books.keep_books(shop.db)
    [row] = shop.db.scalars(select(UsageDay).where(UsageDay.kind == "COPY"))
    assert row.quantity > 0
    texts = [line["text"] for line in shop.billing()["month"]["lines"]]
    assert "Server vps-1" in texts
    assert not any("pr-7" in one for one in texts)


# ───────────────────────── paying ─────────────────────────
@pytest.fixture
def owing(paid_shop: Shop) -> Shop:
    """The invoice for March is open."""
    paid_shop.live(date(2027, 3, 1), date(2027, 4, 3))
    return paid_shop


def pay(shop: Shop, invoice: Invoice) -> str:
    return str(shop.ask("POST", f"/invoices/{invoice.id}/pay", {}, 201)["url"])


def test_paying_on_the_providers_page(owing: Shop) -> None:
    [invoice] = owing.invoices()
    assert pay(owing, invoice) == "https://pay.test/1"
    [page] = owing.provider.pages
    assert (page["amount"], page["buyer"].first_name) == (invoice.total, "Nile")
    assert page["tell"].endswith("/webhooks/payments/paymob")

    owing.message(401, hmac="wrong", order="order-1", amount=invoice.total)
    assert owing.invoices()[0].status == "OPEN"
    owing.message(order="order-1", amount=invoice.total)
    owing.message(order="order-1", amount=invoice.total)  # it is sent again
    [invoice] = owing.invoices()
    assert (invoice.status, invoice.paid_at) == ("PAID", owing.clock.at)
    assert len(owing.db.scalars(select(PaymentEvent)).all()) == 1
    assert owing.db.scalars(select(Credit)).all() == []
    read = owing.world.get(f"/invoices/{invoice.id}")
    assert (read["can_pay_online"], read["payments"][0]["status"]) == (False, "PAID")
    assert "does not wait" in owing.why_not("POST", f"/invoices/{invoice.id}/pay")


def test_the_browser_brings_the_same_message(owing: Shop) -> None:
    [invoice] = owing.invoices()
    pay(owing, invoice)
    query = {"order": "order-1", "amount": str(invoice.total), "hmac": "right"}
    client = owing.world.client
    back = client.get("/payments/paymob/back", params=query, follow_redirects=False)
    assert back.status_code == 303
    page = f"/team/{owing.world.team.id}/invoices/{invoice.id}"
    assert back.headers["location"].endswith(page)
    owing.db.expire_all()
    assert owing.invoices()[0].status == "PAID"
    wrong = client.get(
        "/payments/paymob/back", params={**query, "hmac": "x"}, follow_redirects=False
    )
    assert wrong.headers["location"].endswith("/dashboard")
    assert client.get("/payments/other/back", follow_redirects=False).status_code == 303
    assert client.post("/webhooks/payments/other", json={"type": "TOKEN"}).status_code == 204


def test_a_payment_that_fails_and_then_works(owing: Shop) -> None:
    [invoice] = owing.invoices()
    pay(owing, invoice)
    owing.message(order="order-1", amount=invoice.total, outcome="pending")
    assert owing.db.scalars(select(Payment.status)).all() == ["STARTED"]
    owing.message(order="order-1", amount=invoice.total, outcome="failed")
    assert owing.db.scalars(select(Payment.status)).all() == ["FAILED"]
    owing.message(order="order-1", amount=invoice.total, transaction="t2")
    assert owing.db.scalars(select(Payment.status)).all() == ["PAID"]
    assert owing.invoices()[0].status == "PAID"


def test_money_that_belongs_to_nothing(owing: Shop, hire: Hire) -> None:
    [invoice] = owing.invoices()
    pay(owing, invoice)
    owing.message(order="order-1", amount=1)  # less than the invoice
    owing.message(order="somebody-else", amount=5, transaction="t9")
    assert owing.invoices()[0].status == "OPEN"
    seen = hire("BILLING").get("/billing")["unmatched"]
    assert sorted(event["outcome"] for event in seen) == ["mismatch", "unknown"]


def test_paid_twice_is_credit_for_the_next_invoice(owing: Shop) -> None:
    [invoice] = owing.invoices()
    pay(owing, invoice)
    pay(owing, invoice)
    owing.message(order="order-1", amount=invoice.total)
    owing.message(order="order-2", amount=invoice.total, transaction="t2")
    assert owing.billing()["credit"] == float(invoice.total)
    owing.live(date(2027, 4, 4), date(2027, 5, 3))
    first, second = owing.invoices()
    assert second.number == 2
    assert second.credit == min(first.total, second.subtotal)
    assert owing.billing()["credit"] == float(first.total - second.credit)
    if second.total == 0:
        assert second.status == "PAID"


def test_what_paying_online_needs(owing: Shop, monkeypatch: pytest.MonkeyPatch) -> None:
    [invoice] = owing.invoices()
    path = f"/invoices/{invoice.id}/pay"
    owing.ask("PUT", f"{owing.path}/billing/details", {"name": "Nile", "phone": " "})
    assert "phone number" in owing.why_not("POST", path, {}, 400)
    owing.ask("PUT", f"{owing.path}/billing/details", DETAILS)
    owing.provider.currency = "EGP"  # the page takes another currency
    assert "bank transfer" in owing.why_not("POST", path, {}, 503)
    app.dependency_overrides[get_payment_provider] = lambda: None
    assert "bank transfer" in owing.why_not("POST", path, {}, 503)
    assert get_payment_provider() is None
    for name, value in (
        ("public_key", "a"),
        ("secret_key", "b"),
        ("hmac_secret", "c"),
        ("integrations", "1, x, 2"),
    ):
        monkeypatch.setattr(settings, f"paymob_{name}", value)
    provider = get_payment_provider()
    assert provider is not None
    assert provider.currency == "EGP"
    owing.ask("GET", f"/invoices/{uuid.uuid4()}", status=404)
    owing.ask("POST", f"/invoices/{uuid.uuid4()}/pay", {}, 404)


# ───────────────────────── not paying ─────────────────────────
def listen(shop: Shop) -> None:
    """A webhook that wants to hear about billing."""
    shop.db.add(
        NotificationChannel(
            team_id=shop.world.team.id,
            kind="WEBHOOK",
            name="books",
            topics=["billing"],
            sealed="-",
            created_by=shop.world.owner.id,
        )
    )
    shop.db.commit()


class Mail:
    sent: ClassVar[list[tuple[str, str]]] = []

    def __init__(self, *_: Any, **__: Any) -> None: ...

    def __enter__(self) -> "Mail":
        return self

    def __exit__(self, *_: Any) -> None: ...

    def send_message(self, letter: Any) -> None:
        Mail.sent.append((letter["To"], letter["Subject"]))


def test_a_late_invoice_stops_new_work_and_nothing_else(
    owing: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    Mail.sent = []
    monkeypatch.setattr(send.smtplib, "SMTP", Mail)
    for name, value in (("smtp_host", "mail.test"), ("smtp_starttls", False), ("mail_from", "c@p")):
        monkeypatch.setattr(settings, name, value)
    team = owing.world.team
    listen(owing)
    owing.db.execute(update(Invoice).values(told_at=None))
    owing.db.commit()
    owing.live(date(2027, 4, 4), date(2027, 4, 17))
    assert owing.db.get_one(Team, team.id).unpaid_since is None
    owing.live(date(2027, 4, 18), date(2027, 4, 20))
    [invoice] = owing.invoices()
    owing.db.refresh(team)
    assert team.unpaid_since == datetime(2027, 4, 18, 12, tzinfo=UTC)
    told = owing.db.scalars(select(Notification.event).order_by(Notification.created_at)).all()
    assert sorted(told) == ["INVOICE_DUE", "INVOICE_LATE", "INVOICE_READY"]
    subjects = [subject for _, subject in Mail.sent]
    assert subjects[0].startswith("Invoice CP-000001: $")
    assert subjects[1:] == [
        "Invoice CP-000001 is due soon",
        "Invoice CP-000001 was not paid",
    ]

    # looking and tidying up work, new things do not
    waits = owing.world.deploy(403)["error"]["message"]
    assert "not paid in time" in waits
    assert owing.billing()["unpaid_since"] is not None
    assert owing.ask("GET", owing.path)["paused_reason"].startswith("An invoice was not paid")
    assert "environments" in access_to(owing.db, owing.world.owner, team.id).permissions
    # those days cost nothing
    days = select(UsageDay.day).where(UsageDay.day > date(2027, 4, 17)).distinct()
    assert owing.db.scalars(days).all() == [date(2027, 4, 18)]

    pay(owing, invoice)
    owing.message(order="order-1", amount=invoice.total)
    assert owing.billing()["unpaid_since"] is None
    owing.world.deploy()


def test_a_mail_server_that_is_away_delays_nothing(
    owing: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "smtp_host", "mail.test")
    monkeypatch.setattr(settings, "mail_from", None)
    owing.db.execute(update(Invoice).values(told_at=None))
    owing.db.commit()
    books.keep_books(owing.db)
    assert owing.invoices()[0].told_at is not None


# ───────────────────────── limits ─────────────────────────
def test_free_has_one_environment_and_no_production(shop: Shop) -> None:
    path = f"/projects/{shop.world.project.id}/environments"
    production = {"name": "prod", "size": "production"}
    assert "no production environment" in shop.why_not("POST", path, production, 403)
    full = shop.why_not("POST", path, {"name": "two", "size": "staging"}, 403)
    assert full.startswith("The plan Free holds 1 environment of a project")
    shop.pro()
    shop.ask("POST", path, production, 201)


def call(shop: Shop, analysis: uuid.UUID) -> None:
    shop.db.add(
        AiCall(
            team_id=shop.world.team.id,
            analysis_id=analysis,
            task="understand",
            provider="anthropic",
            outcome="ok",
            input_tokens=1,
            output_tokens=1,
            latency_ms=1,
            created_at=shop.clock.at,
        )
    )


def more_analyses(shop: Shop, count: int) -> None:
    first = shop.db.scalars(select(RepositoryAnalysis)).first()
    assert first is not None
    for _ in range(count):
        analysis = RepositoryAnalysis(
            id=uuid.uuid4(),
            repository_id=first.repository_id,
            commit_id=first.commit_id,
            status="SUCCESS",
        )
        shop.db.add(analysis)
        shop.db.flush()
        call(shop, analysis.id)
        call(shop, analysis.id)  # several questions are one run
    shop.db.commit()


def test_after_the_runs_of_the_plan_rules_work_alone(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "anthropic_api_key", "k")
    team = shop.world.team.id
    more_analyses(shop, 4)
    assert gateway_for(shop.db, team, analysis_id=uuid.uuid4()).available
    more_analyses(shop, 1)
    assert not gateway_for(shop.db, team, analysis_id=uuid.uuid4()).available
    repository = shop.db.scalars(select(RepositoryAnalysis.repository_id)).first()
    started = shop.ask("POST", f"/repositories/{repository}/analyses", {}, 202)
    run_queued_job_inline(shop.db, shop.world.github, uuid.UUID(started["id"]))
    read = shop.ask("GET", f"/analyses/{started['id']}")
    assert read["status"] == "SUCCESS"
    assert "AI_RUNS_USED_UP" in [warning["code"] for warning in read["warnings"]]
    assert gateway_for(shop.db, team).available  # the assistant has a limit of its own
    assert shop.billing()["runs"] == {"made": 5, "included": 5}
    # another month
    shop.clock.go(2027, 4, 1)
    assert runs.may_use_ai(shop.db, team)


def test_more_runs_when_the_team_agreed_to_pay(paid_shop: Shop) -> None:
    shop, team = paid_shop, paid_shop.world.team.id
    more_analyses(shop, 20)
    assert not runs.may_use_ai(shop.db, team)
    limits = {"extra_ai_runs": 2, "budget_usd": None, "budget_stops": False}
    shop.ask("PUT", f"{shop.path}/billing/limits", limits)
    assert runs.may_use_ai(shop.db, team)
    more_analyses(shop, 3)  # one slipped through at the same moment
    assert not runs.may_use_ai(shop.db, team)
    books.keep_books(shop.db)
    # taking the agreement back later does not make them free
    shop.ask("PUT", f"{shop.path}/billing/limits", {**limits, "extra_ai_runs": 0})
    shop.clock.go(2027, 3, 3)
    books.keep_books(shop.db)
    [line] = [line for line in shop.billing()["month"]["lines"] if line["kind"] == "AI_RUNS"]
    assert (line["text"], line["amount"]) == ("2 analyses with AI beyond the 20 of the plan", 1)


# ───────────────────────── leaving a plan ─────────────────────────
def test_less_plan_means_the_team_decides_what_stays(paid_shop: Shop) -> None:
    shop, world = paid_shop, paid_shop.world
    environment = world.environment
    environment.size, environment.protected = "production", True
    shop.db.commit()
    refused = str(shop.choose("FREE", 409))
    assert f"{world.project.name} / dev is a production environment" in refused
    assert "detach" in refused

    path = f"/environments/{environment.id}"
    assert "Type the name" in shop.why_not("POST", f"{path}/detach", {"name": "x"}, 400)
    gone = shop.ask("POST", f"{path}/detach", {"name": "dev"})
    assert str(environment.id) in gone["kept"][0]
    assert world.account.state_bucket in gone["kept"][1]
    shop.ask("GET", path, status=404)
    shop.ask("POST", f"{path}/rollback", {}, 404)
    assert world.aws.called("rds:DeleteDBInstance") == []
    assert shop.choose("FREE")["plan"] == "FREE"
    [listed] = world.get(f"/projects/{world.project.id}/detached")
    assert listed["name"] == "dev"
    # it is not counted any more
    shop.clock.go(2027, 3, 2)
    books.keep_books(shop.db)
    assert shop.db.scalars(select(UsageDay)).all() == []

    assert "no production" in shop.why_not("POST", f"{path}/attach", {}, 403)
    shop.choose("PRO")
    shop.ask("POST", f"{path}/attach", {})
    assert shop.ask("GET", path)["has_infrastructure"] is True
    shop.ask("POST", f"{path}/attach", {}, 404)


def test_what_cannot_be_detached(paid_shop: Shop) -> None:
    shop, world = paid_shop, paid_shop.world
    path = f"/environments/{world.environment.id}"
    body = {"name": "dev"}
    world.environment.power = "OFF"
    shop.db.commit()
    assert "It sleeps now" in shop.why_not("POST", f"{path}/detach", body)
    world.environment.power = "ON"
    copy = copy_of(shop, world.environment)
    assert "still have copies" in shop.why_not("POST", f"{path}/detach", body)
    copy.archived_at = shop.clock.at
    shop.db.commit()
    waiting = world.deploy()
    assert "on its way" in shop.why_not("POST", f"{path}/detach", body)
    world.post(f"/deployments/{waiting['id']}/cancel")
    empty = make_environment(shop.db, world.project, world.account, name="empty")
    nothing = shop.why_not("POST", f"/environments/{empty.id}/detach", {"name": "empty"})
    assert nothing.startswith("Nothing runs here")
    shop.ask("POST", f"/environments/{uuid.uuid4()}/attach", {}, 404)
    # its project cannot be put away either
    assert "still runs" in shop.why_not("POST", f"/projects/{world.project.id}/archive")
    shop.ask("POST", f"{path}/detach", body)
    world.account.status = "DISCONNECTED"
    shop.db.commit()
    assert "not connected any more" in shop.why_not("POST", f"{path}/attach", {})


def test_more_projects_than_the_plan(paid_shop: Shop) -> None:
    shop, world = paid_shop, paid_shop.world
    other = make_environment(shop.db, world.project, world.account, name="two")
    shop.db.execute(
        text(
            "INSERT INTO deployments SELECT (jsonb_populate_record(d, jsonb_build_object("
            "'id', gen_random_uuid(), 'environment_id', CAST(:e AS text), "
            "'idempotency_key', NULL))).* "
            "FROM deployments d"
        ),
        {"e": str(other.id)},
    )
    shop.db.commit()
    assert "runs in dev, two" in str(shop.choose("FREE", 409))
    shop.db.execute(text("UPDATE plans SET limits = limits || '{\"max_projects\": 0}'"))
    shop.db.commit()
    shop.db.expire_all()
    assert "Applications of 1 projects run" in str(shop.choose("FREE", 409))


# ───────────────────────── budgets and real costs ─────────────────────────
def test_a_budget_warns_twice_a_month_at_most(paid_shop: Shop) -> None:
    shop = paid_shop
    listen(shop)
    books.keep_books(shop.db)
    expected = shop.billing()["spend"]["expected"]

    def told() -> list[str]:
        query = select(Notification.message).where(Notification.event == "BUDGET")
        return [message["title"] for message in shop.db.scalars(query)]

    def budget(usd: float) -> None:
        body = {"budget_usd": round(usd, 2), "budget_stops": False}
        shop.ask("PUT", f"{shop.path}/billing/limits", body)
        books.keep_books(shop.db)

    budget(expected * 2)
    assert told() == []
    budget(expected * 1.1)
    assert told() == ["AWS costs are near your budget"]
    books.keep_books(shop.db)
    assert len(told()) == 1
    budget(expected * 0.9)
    assert told()[1:] == ["AWS costs are above your budget"]
    shop.clock.go(2027, 4, 1)
    books.keep_books(shop.db)
    assert len(told()) == 3
    body = {"budget_stops": True}
    assert "Name the amount" in shop.why_not("PUT", f"{shop.path}/billing/limits", body, 400)


def test_a_budget_can_stop_a_plan(paid_shop: Shop) -> None:
    shop, world = paid_shop, paid_shop.world
    other = make_environment(shop.db, world.project, world.account, name="two")
    limits = {"budget_usd": 1, "budget_stops": True}
    shop.ask("PUT", f"{shop.path}/billing/limits", limits)

    def plan(environment: Environment) -> Any:
        made = world.deploy(environment_id=str(environment.id))
        if made["status"] == "SOURCE_QUEUED":
            world.run("source")
        return world.run("plan"), world.get(f"/deployments/{made['id']}")

    status, read = plan(other)
    assert status == "BLOCKED"
    [check] = [c for c in read["policy_results"] if not c["passed"]]
    assert (check["id"], "the team's budget is $1.00" in check["message"]) == ("team_budget", True)
    # what runs may always become cheaper, or stay as it is
    assert plan(world.environment)[0] == "AWAITING_APPROVAL"
    account = shop.db.get_one(BillingAccount, world.team.id)
    account.budget_usd = D(100_000)
    shop.db.commit()
    assert plan(other)[0] == "AWAITING_APPROVAL"


def test_real_costs_replace_the_estimate(paid_shop: Shop, monkeypatch: pytest.MonkeyPatch) -> None:
    shop, world, db = paid_shop, paid_shop.world, paid_shop.db
    account, today = world.account, datetime.now(UTC).date()
    monkeypatch.setattr(clock, "now", lambda: datetime.now(UTC))
    books.keep_books(db)
    yesterday = today - timedelta(days=1)
    db.execute(update(UsageDay).values(day=yesterday))
    db.commit()
    assert not costs.step(db)  # nobody wanted that
    path = f"/aws-accounts/{account.id}/costs"
    assert shop.ask("PUT", path, {"on": True})["reads_costs"] is True

    account.onboarding_version = 3
    db.commit()
    assert costs.step(db)
    assert "Update its stack" in (account.costs_error or "")
    assert not costs.step(db)  # once a day

    def again() -> str | None:
        account.costs_read_at, account.onboarding_version = None, 4
        db.commit()
        assert costs.step(db)
        db.expire_all()
        return account.costs_error

    world.aws.costs = {(yesterday.isoformat(), ""): 9.0}
    assert "does not count by our tag yet" in (again() or "")
    world.aws.fail["ce:GetCostAndUsage"] = "Throttling"
    assert "did not give the costs" in (again() or "")
    world.aws.fail.clear()
    environment = world.environment.id
    world.aws.costs = {
        (yesterday.isoformat(), str(environment)): 3.5,
        ((today - timedelta(days=2)).isoformat(), str(uuid.uuid4())): 100.0,
    }
    assert again() is None
    [row] = db.scalars(select(UsageDay).where(UsageDay.kind == "ENVIRONMENT"))
    assert (row.quantity, row.basis) == (D("3.5"), "aws")
    [asked] = world.aws.called("ce:GetCostAndUsage")[-1:]
    assert asked["Filter"]["Tags"]["Key"] == "cloudpilot:managed-by"
    # what is invoiced already stays
    invoice = Invoice(
        id=uuid.uuid4(),
        number=1,
        team_id=world.team.id,
        plan_name="Pro",
        period_start=yesterday,
        period_end=yesterday,
        currency="USD",
        **dict.fromkeys(("subtotal", "credit", "tax_percent", "tax", "total"), D(0)),
        seller="",
        buyer={},
        due_at=datetime.now(UTC),
    )
    db.add(invoice)
    world.aws.costs[(yesterday.isoformat(), str(environment))] = 7.0
    assert again() is None
    db.refresh(row)
    assert row.quantity == D("3.5")
    shop.ask("PUT", path, {"on": False})
    account.status = "DISCONNECTED"
    db.commit()
    shop.ask("PUT", path, {"on": True}, 404)


def test_working_hours_make_the_estimate_smaller(paid_shop: Shop) -> None:
    shop = paid_shop
    books.keep_books(shop.db)
    [awake] = shop.db.scalars(select(UsageDay.quantity).where(UsageDay.kind == "ENVIRONMENT"))
    shop.world.environment.hours = {"on": True}
    shop.db.commit()
    shop.clock.go(2027, 3, 2)
    books.keep_books(shop.db)
    asleep = shop.db.scalars(
        select(UsageDay.quantity).where(UsageDay.day == date(2027, 3, 2))
    ).one()
    assert 0 < asleep < awake


# ───────────────────────── the end of a team ─────────────────────────
def test_the_end_of_a_team(paid_shop: Shop) -> None:
    shop, world = paid_shop, paid_shop.world
    team = world.team
    shop.live(date(2027, 3, 1), date(2027, 3, 10))
    takes = world.get(f"{shop.path}/closing")
    assert [one["environment"] for one in takes["still_there"]] == ["dev"]
    assert takes["aws_accounts"] == [world.account.aws_account_id]
    assert "Type the name" in shop.why_not("POST", f"{shop.path}/close", {"name": "no"}, 400)
    body = {"name": team.name}
    assert "Something still runs" in shop.why_not("POST", f"{shop.path}/close", body)
    account = world.client.delete("/auth/me", headers=world.h)
    assert account.status_code == 409

    shop.ask("POST", f"/environments/{world.environment.id}/detach", {"name": "dev"})
    leaving = world.client.delete("/auth/me", headers=world.h).json()["error"]["message"]
    assert "Close the team first" in leaving
    last = shop.ask("POST", f"{shop.path}/close", body)
    [invoice] = shop.invoices()
    assert last == {"closed": False, "invoice_id": str(invoice.id)}
    assert invoice.period_end == date(2027, 3, 9)
    assert shop.ask("POST", f"{shop.path}/close", body)["closed"] is False
    assert len(shop.invoices()) == 1

    pay(shop, invoice)
    shop.message(order="order-1", amount=invoice.total)
    assert shop.ask("POST", f"{shop.path}/close", body) == {"closed": True, "invoice_id": None}
    shop.db.expire_all()
    assert team.closed_at is not None
    assert world.account.status == "DISCONNECTED"
    assert shop.db.scalars(select(TeamMember)).all() == []
    shop.ask("GET", shop.path, status=404)
    actions = shop.db.scalars(select(AuditLog.action).order_by(AuditLog.created_at.desc())).all()
    assert actions[0] == "TEAM_CLOSED"
    # nothing is written for it any more
    shop.live(date(2027, 4, 1), date(2027, 4, 3))
    assert len(shop.invoices()) == 1
    # a month later its content is gone, and its invoices are not
    assert farewell.forget(shop.db) == 0
    team.closed_at = datetime.now(UTC) - timedelta(days=31)
    shop.db.commit()
    assert farewell.forget(shop.db) == 1
    assert farewell.forget(shop.db) == 0
    shop.db.expire_all()
    assert shop.db.scalars(select(RepositoryAnalysis.analysis_data)).all() == [None]
    assert world.environment.settings == {}
    [deployment] = shop.db.scalars(select(Deployment))
    assert (deployment.config, deployment.outputs) == ({}, None)
    assert shop.db.scalars(select(EnvironmentVariable)).all() == []
    assert len(shop.invoices()) == 1
    # and the person can go as well
    assert world.client.delete("/auth/me", headers=world.h).status_code == 204


# ───────────────────────── staff ─────────────────────────
def test_staff_give_credit_and_more_than_a_little_takes_two(owing: Shop, hire: Hire) -> None:
    first, second = hire("BILLING"), hire("BILLING")
    path = f"/customers/{owing.world.team.id}"
    assert first.post(f"{path}/credit", 200, amount="60")["done"] is True
    # sixty more are a hundred and twenty
    asked = first.post(f"{path}/credit", 200, amount="60")
    assert asked["done"] is False
    [change] = first.get("/changes")
    assert change["text"] == f"Give {owing.world.team.name} a credit of $60.00"
    second.ask("POST", f"/changes/{asked['change_id']}/decision", 204, agree=True)
    read = first.get(f"{path}/billing")
    assert (read["credit"], len(read["credits"]), read["plan"]) == (120, 2, "Pro")
    assert read["invoices"][0]["name"] == "CP-000001"
    assert owing.billing()["credit"] == 120


def test_a_refund_goes_back_the_way_it_came(owing: Shop, hire: Hire) -> None:
    [invoice] = owing.invoices()
    pay(owing, invoice)
    staff, second = hire("BILLING"), hire("SUPERADMIN")
    [started] = owing.db.scalars(select(Payment))
    staff.post(f"/payments/{started.id}/refund", 409, amount="5")
    owing.message(order="order-1", amount=invoice.total)
    path = f"/payments/{started.id}/refund"
    staff.post(path, 400, amount="100000")
    staff.post(f"/payments/{uuid.uuid4()}/refund", 404, amount="5")
    assert staff.post(path, 200, amount="5")["done"] is True
    owing.provider.refuses = True
    assert payments.send_refunds(owing.db, owing.provider) == 1
    owing.provider.refuses = False
    assert staff.get("/billing")["refunds"][0]["status"] == "FAILED"
    staff.post(path, 200, amount="5")
    assert payments.send_refunds(owing.db, owing.provider) == 1
    assert payments.send_refunds(owing.db, owing.provider) == 0
    assert owing.provider.refunds == [("t1", D("5.00"))]
    [paid] = owing.world.get(f"/invoices/{invoice.id}")["payments"]
    assert paid["refunded"] == 5
    assert payments.send_refunds(owing.db, None) == 0
    books.give_back(owing.db)

    # above the limit
    settings_limit = settings.billing_alone_up_to_usd
    settings.billing_alone_up_to_usd = D(10)
    try:
        asked = staff.post(path, 200, amount="6")
        assert asked["done"] is False
        second.ask("POST", f"/changes/{asked['change_id']}/decision", 204, agree=True)
        assert payments.send_refunds(owing.db, owing.provider) == 1
        # one that came around the console
        owing.db.add(
            Refund(payment_id=started.id, amount=D(8), reason="-", asked_by=staff.person.id)
        )
        owing.db.commit()
        payments.send_refunds(owing.db, owing.provider)
    finally:
        settings.billing_alone_up_to_usd = settings_limit
    assert [amount for _, amount in owing.provider.refunds] == [D(5), D(6)]
    failed = owing.db.scalars(select(Refund).where(Refund.amount == 8)).one()
    assert failed.error == "A second person did not agree to this."


def test_a_bank_transfer_and_more_time(owing: Shop, hire: Hire) -> None:
    staff = hire("BILLING")
    [invoice] = owing.invoices()
    owing.live(date(2027, 4, 4), date(2027, 4, 18))
    assert staff.get("/billing")["open"][0]["late"] is True
    staff.post(f"/invoices/{invoice.id}/more-time", days=7)
    assert owing.billing()["unpaid_since"] is None
    path = f"/invoices/{invoice.id}/transfer"
    staff.post(f"/invoices/{uuid.uuid4()}/transfer", 404, reference="TR-1")
    assert staff.post(path, 200, reference="TR-1")["done"] is True
    assert owing.invoices()[0].status == "PAID"
    staff.post(path, 409, reference="TR-1")
    [payment] = owing.db.scalars(select(Payment))
    refused = staff.post(f"/payments/{payment.id}/refund", 400, amount="1")
    assert "by bank transfer" in refused["error"]["message"]
    seen = staff.get("/billing")
    assert seen["paid_30_days"][0]["currency"] == "USD"
    assert [month["first"] for month in seen["months"]][-2:] == ["2027-03-01", "2027-04-01"]
    assert seen["months"][-1]["paid"] == seen["paid_30_days"]
    assert seen["months"][-2]["aws_usd"] > 0


def test_a_transfer_is_noted_once_and_a_big_one_by_two(
    owing: Shop, hire: Hire, monkeypatch: pytest.MonkeyPatch
) -> None:
    first, second = hire("BILLING"), hire("BILLING")
    [invoice] = owing.invoices()
    monkeypatch.setattr(settings, "billing_alone_up_to_usd", D(1))
    asked = first.post(f"/invoices/{invoice.id}/transfer", 200, reference="TR-9")
    other = first.post(f"/invoices/{invoice.id}/take-back", 200)
    texts = " | ".join(change["text"] for change in first.get("/changes"))
    assert "by bank, TR-9" in texts
    assert "Take back CP-000001" in texts
    second.ask("POST", f"/changes/{asked['change_id']}/decision", 204, agree=True)
    second.ask("POST", f"/changes/{other['change_id']}/decision", 409, agree=True)
    assert owing.invoices()[0].status == "PAID"


def test_a_wrong_invoice_is_taken_back_and_written_again(owing: Shop, hire: Hire) -> None:
    staff = hire("BILLING")
    staff.post(f"/customers/{owing.world.team.id}/credit", 200, amount="10")
    [first] = owing.invoices()
    assert staff.post(f"/invoices/{first.id}/take-back", 200)["done"] is True
    owing.live(date(2027, 4, 4), date(2027, 4, 4))
    first, second = owing.invoices()
    assert (first.status, second.number, second.credit) == ("VOID", 2, D(10))
    assert second.subtotal == first.subtotal
    # the credit of one that is taken back is there again
    staff.post(f"/invoices/{second.id}/take-back", 200)
    assert owing.billing()["credit"] == 10
    assert owing.world.get(f"/invoices/{first.id}")["void_reason"] == "Ticket 4711"
    # somebody pays the old one
    pay_order = Payment(
        team_id=first.team_id,
        invoice_id=first.id,
        provider="paymob",
        provider_order="old",
        amount=first.total,
        currency="USD",
    )
    owing.db.add(pay_order)
    owing.db.commit()
    owing.message(order="old", amount=first.total)
    assert owing.billing()["credit"] == pytest.approx(10 + float(first.total))


def test_new_prices_need_two_people_and_change_nobody(paid_shop: Shop, hire: Hire) -> None:
    first, second = hire("BILLING"), hire("BILLING")
    prices = {"project": 39, "environment": 10, "server": 15, "ai_runs_included": 20, "ai_run": 1}
    asked = first.post("/prices", 200, plan="PRO", currency="USD", prices=prices)
    assert first.get("/changes")[0]["text"] == "Publish prices 2 of Pro, in USD"
    first.ask("POST", f"/changes/{asked['change_id']}/decision", 403, agree=True)
    assert paid_shop.billing()["plans"][1]["prices"]["project"] == 29
    second.ask("POST", f"/changes/{asked['change_id']}/decision", 204, agree=True)

    versions = [one for one in first.get("/prices") if one["plan"] == "PRO"]
    assert [(v["number"], v["status"], v["teams"]) for v in versions] == [
        (2, "LIVE", 0),
        (1, "RETIRED", 1),
    ]
    offers = paid_shop.billing()["plans"]
    assert [(o["code"], o["prices"]["project"]) for o in offers if o["current"]] == [("PRO", 29)]
    assert ("PRO", 39, False) in [(o["code"], o["prices"]["project"], o["current"]) for o in offers]
    refused = first.post("/prices", 200, plan="PRO", currency="EGP", prices=prices)
    second.ask("POST", f"/changes/{refused['change_id']}/decision", 204, agree=False)
    assert first.get("/prices")[-1]["plan"] == "PRO"
    assert "REFUSED" in [one["status"] for one in first.get("/prices")]


def test_the_currency_of_a_month(paid_shop: Shop, hire: Hire) -> None:
    first, second = hire("BILLING"), hire("BILLING")
    prices = {"project": 900, "environment": 1, "server": 1, "ai_runs_included": 1, "ai_run": 1}
    asked = first.post("/prices", 200, plan="PRO", currency="EGP", prices=prices)
    second.ask("POST", f"/changes/{asked['change_id']}/decision", 204, agree=True)
    books.keep_books(paid_shop.db)
    [pounds] = [o for o in paid_shop.billing()["plans"] if o["currency"] == "EGP"]
    body = {"price_version_id": pounds["price_version_id"]}
    paid_shop.clock.go(2027, 3, 2)
    refused = paid_shop.why_not("PUT", f"{paid_shop.path}/plan", body)
    assert "counted in USD already" in refused
    paid_shop.clock.go(2027, 4, 1)
    assert paid_shop.ask("PUT", f"{paid_shop.path}/plan", body)["month"]["currency"] == "EGP"


# ───────────────────────── before there is an account ─────────────────────────
def test_prices_for_everybody(shop: Shop, monkeypatch: pytest.MonkeyPatch) -> None:
    client = shop.world.client
    read = client.get("/plans").json()
    assert read["enabled"] is True
    assert [(p["code"], p["prices"]["project"]) for p in read["plans"]] == [
        ("FREE", 0),
        ("PRO", 29),
        ("AGENCY", 19),
    ]
    monkeypatch.setattr(settings, "billing_enabled", False)
    assert client.get("/plans").json()["enabled"] is False

    asked = {"projects": 1, "environments": 3, "aws_usd": 335, "servers": 1}
    free, pro, agency = client.get("/plans/estimate", params=asked).json()
    assert (free["total"], free["fits"]) == (0, False)
    assert pro["total"] == pytest.approx(29 + 10 + 33.5 + 15, abs=0.02)
    assert pro["fits"] is True
    assert [line["kind"] for line in pro["lines"]] == [
        "PROJECT",
        "ENVIRONMENT",
        "AWS_SHARE",
        "SERVER",
    ]
    assert agency["total"] > pro["total"]
    [_, pro, agency] = client.get("/plans/estimate", params={**asked, "projects": 12}).json()
    assert agency["total"] < pro["total"]
    # a tenth is a tenth, also of many small environments
    many = client.get("/plans/estimate", params={"projects": 12, "aws_usd": 100}).json()[1]
    assert many["total"] == 12 * 29 + 10
    # the upper limit counts for each environment
    large = client.get("/plans/estimate", params={"environments": 1, "aws_usd": 90000}).json()[1]
    assert large["total"] == 29 + 300
    assert client.get("/plans/estimate", params={"projects": 0}).status_code == 422
