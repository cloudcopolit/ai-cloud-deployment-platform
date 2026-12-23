"""What a month comes to, without a database: the same days and prices give the same lines."""

import hashlib
import hmac
import json
import uuid
from datetime import date, timedelta
from decimal import Decimal as D
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from app.core.errors import Unauthorized, UpstreamError
from app.integrations.payments import _SIGNED, Buyer, Paymob
from app.modules.billing.catalog import FIRST
from app.modules.billing.prices import Line, Prices, Step, Use, money, month_lines, share_of

PRO, AGENCY = FIRST["PRO"][2], FIRST["AGENCY"][2]
SHOP, BLOG = uuid.uuid4(), uuid.uuid4()
NAMES = {SHOP: "shop", BLOG: "blog"}
MARCH = [date(2027, 3, 1) + timedelta(days=n) for n in range(31)]


def running(
    project: uuid.UUID, name: str, monthly: float = 0, days: list[date] = MARCH, basis: str = "plan"
) -> list[Use]:
    environment = uuid.uuid4()
    label = f"{NAMES[project]} / {name}"
    cost = D(str(monthly)) / 31
    return [Use(day, "ENVIRONMENT", label, cost, project, environment, basis=basis) for day in days]


def runs(count: int, day: date = MARCH[4]) -> list[Use]:
    return [Use(day, "AI_RUNS", "Analyses with AI", D(count))]


def bill(prices: Prices, *uses: list[Use], **more: Any) -> list[Line]:
    given = {"days": MARCH, "length": 31, "projects": NAMES, **more}
    return month_lines(prices, "USD", [use for part in uses for use in part], **given)


def said(lines: list[Line]) -> list[tuple[str, str]]:
    return [(line.text, str(line.amount)) for line in lines]


# ───────────────────────── a month ─────────────────────────
def test_the_worked_example_of_the_price_model() -> None:
    lines = bill(
        PRO, running(SHOP, "prod", 225), running(SHOP, "staging", 70), running(SHOP, "dev", 41)
    )
    assert said(lines) == [
        ("Project shop", "29.00"),
        ("Environments of shop beyond 2", "10.00"),
        ("Looking after shop / dev at AWS", "4.10"),
        ("Looking after shop / prod at AWS", "22.50"),
        ("Looking after shop / staging at AWS", "7.00"),
    ]
    assert sum(line.amount for line in lines) == D("72.60")
    assert lines[3].how == "10% of $225.00, as its plan estimated it"


def test_a_part_of_a_month_costs_its_part() -> None:
    lines = bill(PRO, running(SHOP, "prod", 0, MARCH[:10]))
    assert (lines[0].amount, lines[0].how) == (D("9.35"), "$29.00 a month, 10 of 31 days")
    # two environments one after the other are never more than two at once
    assert len(bill(PRO, running(SHOP, "a", 0, MARCH[:10]), running(SHOP, "b", 0), [])) == 1


def test_several_extra_environments_are_counted_by_day() -> None:
    lines = bill(PRO, *(running(SHOP, name) for name in "abcd"))
    assert said(lines)[1] == ("Environments of shop beyond 2", "20.00")
    assert lines[1].how == "$10.00 a month each: 2 environments more, 62 days in all"


def test_the_share_goes_down_in_steps_and_has_a_limit() -> None:
    assert share_of(D(1000), PRO.aws_share) == 100
    assert share_of(D(10_000), PRO.aws_share) == 730
    assert share_of(D(12_000), PRO.aws_share) == 830
    assert share_of(D(0), PRO.aws_share) == share_of(D(50), []) == 0
    lines = bill(PRO, running(SHOP, "prod", 10_000, basis="aws"))
    assert lines[1].amount == 300
    assert lines[1].how.endswith("of $10,000.00, as AWS counted it; never more than $300.00")
    lines = bill(PRO, running(SHOP, "prod", 1500), running(SHOP, "dev", 500))
    assert [str(line.amount) for line in lines[1:]] == ["42.50", "127.50"]
    assert lines[1].how == (
        "10% of the first $1,000, 7% up to $10,000, 5% above, of $500.00, as its plan estimated "
        "it; the steps count for the $2,000.00 of all environments"
    )
    mixed = running(SHOP, "prod", 310, MARCH[:15], basis="aws")
    other = [
        Use(day, "ENVIRONMENT", "shop / prod", D(10), SHOP, mixed[0].environment_id, basis="plan")
        for day in MARCH[15:]
    ]
    assert "in part as its plan estimated it" in bill(PRO, mixed, other)[1].how


def test_an_agency_pays_for_ten_places() -> None:
    lines = bill(AGENCY, running(SHOP, "prod"), running(BLOG, "prod"))
    assert said(lines) == [
        ("Project blog", "19.00"),
        ("Project shop", "19.00"),
        ("Projects up to the 10 this plan starts with", "152.00"),
    ]
    assert sum(line.amount for line in bill(AGENCY)) == 190


def test_servers_have_a_price_and_no_share() -> None:
    server = uuid.uuid4()
    days = [Use(day, "SERVER", "vps-1", D(1), server_id=server) for day in MARCH]
    lines = bill(PRO, days, running(SHOP, "prod", 0, basis=""))
    assert said(lines) == [("Project shop", "29.00"), ("Server vps-1", "15.00")]


def test_runs_beyond_the_plan() -> None:
    shop, blog = running(SHOP, "prod"), running(BLOG, "prod", 0, MARCH[:1])
    assert len(bill(PRO, shop, runs(20))) == 1
    [_, line] = bill(PRO, shop, runs(23))
    assert said([line]) == [("3 analyses with AI beyond the 20 of the plan", "1.50")]
    assert len(bill(PRO, shop, blog, runs(23))) == 2  # two projects hold 40
    assert len(bill(PRO, shop, runs(23), runs_free=30)) == 1  # staff gave more


def test_copies_for_pull_requests_and_free_plans_cost_nothing() -> None:
    copy = Use(MARCH[0], "COPY", "shop / pr-7", D(1), SHOP, uuid.uuid4(), basis="plan")
    assert bill(PRO, [copy]) == []
    assert bill(FIRST["FREE"][2], running(SHOP, "dev", 40), runs(9)) == []


def test_only_the_days_of_a_plan_count() -> None:
    lines = bill(PRO, running(SHOP, "prod", 310), days=MARCH[20:])
    assert said(lines) == [("Project shop", "10.29"), ("Looking after shop / prod at AWS", "11.00")]


def test_another_currency() -> None:
    prices = PRO.model_copy(update={"project": D(900), "usd_rate": D(50), "aws_share_limit": None})
    uses = running(SHOP, "prod", 100)
    lines = month_lines(prices, "EGP", uses, days=MARCH, length=31, projects=NAMES)
    assert [line.amount for line in lines] == [900, 500]
    assert "of $100.00" in lines[1].how
    assert money(D(1234), "EGP") == "EGP 1,234.00"


def test_prices_that_make_no_sense() -> None:
    def steps(*ends: int | None) -> list[dict[str, Any]]:
        return [{"up_to_usd": end, "percent": 1} for end in ends]

    for wrong in (steps(10), steps(None, None), steps(20, 10, None), steps(10, 10, None)):
        with pytest.raises(ValidationError):
            Prices.model_validate({**PRO.model_dump(), "aws_share": wrong})
    with pytest.raises(ValidationError):
        Step(up_to_usd=None, percent=D(101))


# ───────────────────────── the payment provider ─────────────────────────
SECRET = "only-paymob-and-we-know"


def transaction(**changes: Any) -> dict[str, Any]:
    """As Paymob's documentation shows one."""
    return {
        "id": 192036465,
        "pending": False,
        "amount_cents": 7260,
        "success": True,
        "is_auth": False,
        "is_capture": False,
        "is_standalone_payment": True,
        "is_voided": False,
        "is_refunded": False,
        "is_3d_secure": True,
        "integration_id": 4097558,
        "has_parent_transaction": False,
        "order": {"id": 217503754, "merchant_order_id": "CP-000001-abc"},
        "created_at": "2027-04-03T11:33:44.592345",
        "currency": "EGP",
        "error_occured": False,
        "owner": 302852,
        "source_data": {"pan": "2346", "type": "card", "sub_type": "MasterCard"},
        **changes,
    }


def sign(sent: dict[str, Any]) -> str:
    text = ""
    for name in _SIGNED:
        value: Any = sent
        for part in name.split("."):
            value = value[part]
        text += str(value).lower() if isinstance(value, bool) else str(value)
    return hmac.new(SECRET.encode(), text.encode(), hashlib.sha512).hexdigest()


def paymob(answer: Any = None, status: int = 200) -> tuple[Paymob, list[httpx.Request]]:
    asked: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        return httpx.Response(status, json=answer)

    provider = Paymob(
        url="https://pay.example/",
        public_key="pk",
        secret_key="sk",
        hmac_secret=SECRET,
        integrations=[11, 12],
        currency="EGP",
        transport=httpx.MockTransport(handle),
    )
    return provider, asked


def test_the_order_of_the_signed_fields() -> None:
    """The text from Paymob's documentation, for the example above."""
    provider, _ = paymob()
    text = (
        "72602027-04-03T11:33:44.592345EGPfalsefalse1920364654097558truefalsefalsefalsetruefalse"
        "217503754302852false2346MasterCardcardtrue"
    )
    signature = hmac.new(SECRET.encode(), text.encode(), hashlib.sha512).hexdigest()
    message = provider.read(transaction(), signature)
    assert (message.order, message.transaction) == ("217503754", "192036465")
    assert (message.amount, message.currency, message.outcome) == (D("72.60"), "EGP", "paid")
    # nothing about the card is kept
    assert "2346" not in json.dumps(message.facts)


def test_the_same_message_through_the_browser() -> None:
    provider, _ = paymob()
    sent = transaction()
    flat = {key: str(value) for key, value in sent.items() if not isinstance(value, dict)}
    flat = {
        key: value.lower() if value in {"True", "False"} else value for key, value in flat.items()
    }
    flat |= {f"source_data.{key}": value for key, value in sent["source_data"].items()}
    assert provider.read({**flat, "order": "217503754"}, sign(sent)).outcome == "paid"


@pytest.mark.parametrize(
    ("changes", "outcome"),
    [
        ({"success": False}, "failed"),
        ({"error_occured": True}, "failed"),
        ({"pending": True, "success": False}, "pending"),
        ({"is_refunded": True}, "refund"),
        ({"is_voided": True}, "refund"),
        ({"has_parent_transaction": True}, "refund"),
    ],
)
def test_what_a_message_means(changes: dict[str, Any], outcome: str) -> None:
    provider, _ = paymob()
    sent = transaction(**changes)
    assert provider.read(sent, sign(sent)).outcome == outcome


def test_a_message_that_was_changed_or_made_up() -> None:
    provider, _ = paymob()
    right = sign(transaction())
    for sent, signature in (
        (transaction(amount_cents=1), right),
        (transaction(order={"id": 1}), right),
        (transaction(), "0" * 128),
        (transaction(), ""),
        ({}, right),
    ):
        with pytest.raises(Unauthorized):
            provider.read(sent, signature)
    nameless = transaction(amount_cents="x")
    with pytest.raises(Unauthorized, match="names no amount"):
        provider.read(nameless, sign(nameless))


def test_opening_the_page() -> None:
    provider, asked = paymob({"intention_order_id": 5, "client_secret": "cs&1"}, 201)
    page = provider.open_page(
        reference="CP-000001-ab",
        amount=D("72.60"),
        text="CloudPilot CP-000001",
        buyer=Buyer("Mariam", "Ali", "m@example.com", "+201000000000"),
        back="https://api.example/back",
        tell="https://api.example/tell",
    )
    assert (page.order, page.url) == (
        "5",
        "https://pay.example/unifiedcheckout/?publicKey=pk&clientSecret=cs%261",
    )
    [request] = asked
    body = json.loads(request.content)
    assert request.headers["authorization"] == "Token sk"
    assert (body["amount"], body["currency"], body["payment_methods"]) == (7260, "EGP", [11, 12])
    assert sum(item["amount"] * item["quantity"] for item in body["items"]) == body["amount"]
    assert body["special_reference"] == "CP-000001-ab"


def test_a_provider_that_does_not_do_it() -> None:
    buyer = Buyer("a", "b", "c@example.com", "1")
    about = {
        "reference": "r",
        "amount": D(1),
        "text": "t",
        "buyer": buyer,
        "back": "b",
        "tell": "t",
    }
    for answer, status in (({}, 201), ({}, 500), ([], 200), (None, 404)):
        provider, _ = paymob(answer, status)
        with pytest.raises(UpstreamError):
            provider.open_page(**about)  # type: ignore[arg-type]
    provider, _ = paymob({"success": False})
    with pytest.raises(UpstreamError, match="refused the refund"):
        provider.refund("1", D(5))


def test_a_refund() -> None:
    for answer in ({"id": 9, "success": True}, {"obj": {"id": 9, "success": "true"}}):
        provider, asked = paymob(answer)
        assert provider.refund("192036465", D("5.50")) == "9"
        assert json.loads(asked[0].content) == {"transaction_id": "192036465", "amount_cents": 550}
