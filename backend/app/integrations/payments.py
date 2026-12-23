"""Paying an invoice on somebody else's page. We never see a card: a customer goes to the payment
provider, and the provider tells us, signed, what came of it (ADR-072)."""

from __future__ import annotations

import hashlib
import hmac
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal, Protocol
from urllib.parse import urlencode

import httpx

from app.core.config import settings
from app.core.errors import Unauthorized, UpstreamError

logger = logging.getLogger("cloudpilot.payments")
Outcome = Literal["paid", "failed", "pending", "refund"]


@dataclass(frozen=True)
class Buyer:
    first_name: str
    last_name: str
    email: str
    phone: str


@dataclass(frozen=True)
class Page:
    """Where the customer pays."""

    order: str  # the provider's name for this attempt; its messages carry it
    url: str


@dataclass(frozen=True)
class Message:
    """What the provider says about one transaction. Only what its signature covers."""

    order: str
    transaction: str
    amount: Decimal
    currency: str
    outcome: Outcome
    key: str  # the same message twice has the same
    facts: dict[str, Any]


class PaymentProvider(Protocol):
    name: str
    currency: str

    def open_page(
        self, *, reference: str, amount: Decimal, text: str, buyer: Buyer, back: str, tell: str
    ) -> Page: ...

    def read(self, sent: Mapping[str, Any], signature: str) -> Message: ...

    def refund(self, transaction: str, amount: Decimal) -> str: ...


def in_cents(amount: Decimal) -> int:
    return int((amount * 100).to_integral_value())


# In this order, without anything between them (Paymob, "HMAC Transaction Callback").
_SIGNED = (
    "amount_cents",
    "created_at",
    "currency",
    "error_occured",
    "has_parent_transaction",
    "id",
    "integration_id",
    "is_3d_secure",
    "is_auth",
    "is_capture",
    "is_refunded",
    "is_standalone_payment",
    "is_voided",
    "order.id",
    "owner",
    "pending",
    "source_data.pan",
    "source_data.sub_type",
    "source_data.type",
    "success",
)
# where the customer's browser brings them back, the order has another name
_OTHER_NAMES = {"order.id": ("order", "order_id")}
_ABOUT_A_CARD = frozenset({"source_data.pan", "source_data.sub_type", "source_data.type"})


def _value(sent: Mapping[str, Any], name: str) -> Any:
    """``order.id``, nested as in the message to the server or flat as in an address."""
    for one in (name, *_OTHER_NAMES.get(name, ())):
        if one in sent and not isinstance(sent[one], Mapping):
            return sent[one]
    head, _, rest = name.partition(".")
    inner = sent.get(head)
    return inner.get(rest) if rest and isinstance(inner, Mapping) else None


def _said(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return "" if value is None else str(value)


class Paymob:
    """https://developers.paymob.com: an "intention" gives a page, a callback says what came of
    it."""

    name = "paymob"

    def __init__(
        self,
        *,
        url: str,
        public_key: str,
        secret_key: str,
        hmac_secret: str,
        integrations: list[int],
        currency: str,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._url, self._public_key = url.rstrip("/"), public_key
        self._secret_key, self._hmac_secret = secret_key, hmac_secret
        self._integrations, self.currency = integrations, currency
        self._transport = transport

    def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        headers = {"Authorization": f"Token {self._secret_key}"}
        try:
            with httpx.Client(timeout=20, transport=self._transport) as client:
                answer = client.post(f"{self._url}{path}", json=body, headers=headers)
                answer.raise_for_status()
                found = answer.json()
        except (httpx.HTTPError, ValueError) as exc:
            status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
            logger.warning("paymob_refused", extra={"context": {"path": path, "status": status}})
            raise UpstreamError(
                "The payment provider did not answer as expected. Try again in a minute."
            ) from exc
        if not isinstance(found, dict):
            raise UpstreamError("The payment provider did not answer as expected.")
        return found

    def open_page(
        self, *, reference: str, amount: Decimal, text: str, buyer: Buyer, back: str, tell: str
    ) -> Page:
        cents = in_cents(amount)
        found = self._post(
            "/v1/intention/",
            {
                "amount": cents,
                "currency": self.currency,
                "payment_methods": self._integrations,
                "items": [{"name": text[:50], "amount": cents, "description": text, "quantity": 1}],
                "billing_data": {
                    "first_name": buyer.first_name,
                    "last_name": buyer.last_name,
                    "email": buyer.email,
                    "phone_number": buyer.phone,
                },
                "special_reference": reference,
                "notification_url": tell,
                "redirection_url": back,
                "expiration": 3600,
            },
        )
        order, secret = found.get("intention_order_id"), found.get("client_secret")
        if order is None or not secret:
            raise UpstreamError("The payment provider opened no page. Try again in a minute.")
        query = urlencode({"publicKey": self._public_key, "clientSecret": secret})
        return Page(order=str(order), url=f"{self._url}/unifiedcheckout/?{query}")

    def read(self, sent: Mapping[str, Any], signature: str) -> Message:
        signed = "".join(_said(_value(sent, name)) for name in _SIGNED)
        right = hmac.new(self._hmac_secret.encode(), signed.encode(), hashlib.sha512).hexdigest()
        if not hmac.compare_digest(right.encode(), signature.lower().encode()):
            raise Unauthorized("This message was not signed by the payment provider.")
        facts = {name: _said(_value(sent, name)) for name in _SIGNED if name not in _ABOUT_A_CARD}

        def yes(name: str) -> bool:
            return facts[name].lower() == "true"

        # a refund is a transaction of its own, or a mark on the one it takes back
        back = yes("is_refunded") or yes("is_voided") or yes("has_parent_transaction")
        outcome: Outcome = (
            "refund"
            if back
            else "pending"
            if yes("pending")
            else "paid"
            if yes("success") and not yes("error_occured")
            else "failed"
        )
        try:
            amount = Decimal(int(facts["amount_cents"])) / 100
        except ValueError as exc:
            raise Unauthorized("This message names no amount.") from exc
        return Message(
            order=facts["order.id"],
            transaction=facts["id"],
            amount=amount,
            currency=facts["currency"],
            outcome=outcome,
            key=f"{facts['id']}:{outcome}",
            facts=facts,
        )

    def refund(self, transaction: str, amount: Decimal) -> str:
        found = self._post(
            "/api/acceptance/void_refund/refund",
            {"transaction_id": transaction, "amount_cents": in_cents(amount)},
        )
        # older answers have the transaction inside "obj", and booleans as text
        inner = found.get("obj")
        about: Mapping[str, Any] = inner if isinstance(inner, Mapping) else found
        if _said(about.get("success")).lower() != "true":
            raise UpstreamError("The payment provider refused the refund.")
        return str(about.get("id") or "")


def get_payment_provider() -> PaymentProvider | None:
    """None: nothing is set up, so invoices are paid by bank transfer or not at all."""
    ids = [int(one) for one in settings.paymob_integrations.split(",") if one.strip().isdigit()]
    public_key, secret_key = settings.paymob_public_key, settings.paymob_secret_key
    if not (public_key and secret_key and settings.paymob_hmac_secret and ids):
        return None
    return Paymob(
        url=settings.paymob_url,
        public_key=public_key,
        secret_key=secret_key,
        hmac_secret=settings.paymob_hmac_secret,
        integrations=ids,
        currency=settings.paymob_currency,
    )
