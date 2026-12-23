"""Sends what app.alerts.tell wrote. A worker does it; several may, each message goes out once."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import smtplib
import ssl
import time
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.alerts import box
from app.core.config import settings
from app.core.errors import CloudPilotError
from app.core.permissions import access_to
from app.models import Environment, Notification, NotificationChannel, User
from app.servers.names import PublicOnly

logger = logging.getLogger("cloudpilot.alerts")
TIMEOUT_S = 10
# after each failure; then it is given up, because old news about an alert only confuses
WAITS = (timedelta(seconds=30), timedelta(minutes=2), timedelta(minutes=10), timedelta(minutes=30))


_TURNED_ON = "You get this because you turned it on in CloudPilot, under Members and access."


class NotSentError(Exception):
    """Why, in words for the team. ``final``: trying again cannot help."""

    def __init__(self, why: str, *, final: bool = False) -> None:
        super().__init__(why)
        self.final = final


def next_message(db: Session) -> Notification | None:
    """Take one message, so that no other worker sends it at the same time."""
    now = datetime.now(UTC)
    row = db.scalar(
        select(Notification)
        .where(Notification.status == "QUEUED", Notification.next_at <= now)
        .order_by(Notification.next_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if row is None:
        db.rollback()
        return None
    row.attempts += 1
    # if this process dies while it sends, somebody tries again then
    row.next_at = now + WAITS[min(row.attempts, len(WAITS)) - 1]
    db.commit()
    return row


def send_next(db: Session) -> bool:
    row = next_message(db)
    if row is None:
        return False
    channel = db.get_one(NotificationChannel, row.channel_id)
    try:
        if channel.removed_at is not None:
            raise NotSentError("The channel was removed.", final=True)
        _send(db, channel, row)
    except NotSentError as exc:
        if exc.final or row.attempts > len(WAITS):
            row.status = "GIVEN_UP"
        channel.last_error = str(exc)[:300]
        logger.warning(
            "message_not_sent",
            extra={"context": {"channel": str(channel.id), "kind": channel.kind, "why": str(exc)}},
        )
    else:
        row.status, channel.last_error = "SENT", None
        channel.last_sent_at = datetime.now(UTC)
    db.commit()
    return True


def _send(db: Session, channel: NotificationChannel, row: Notification) -> None:
    if channel.kind == "EMAIL":
        mail(_reader(db, channel, row), row.message, _TURNED_ON)
        return
    try:
        target = box.open_box(channel.id, channel.sealed or "")
    except CloudPilotError as exc:
        raise NotSentError(exc.message, final=True) from exc
    if channel.kind == "SLACK":
        _post(target["url"], json.dumps(slack_body(row.message)).encode(), {})
    else:
        body = json.dumps(webhook_body(row), sort_keys=True).encode()
        _post(target["url"], body, signature(target["key"], body, int(time.time())))


# ───────────────────────── e-mail ─────────────────────────
def _reader(db: Session, channel: NotificationChannel, row: Notification) -> str:
    """The address of the member, if this environment is still theirs to see."""
    user = db.get_one(User, channel.user_id)
    environment = db.get(Environment, row.environment_id) if row.environment_id else None
    try:
        access_to(
            db,
            user,
            channel.team_id,
            project_id=environment.project_id if environment else None,
            environment=environment,
        )
    except CloudPilotError as exc:
        raise NotSentError("This person is no longer in the team.", final=True) from exc
    if not user.email or user.closed_at is not None:
        raise NotSentError("This person has no e-mail address.", final=True)
    return user.email


def mail(address: str, message: Mapping[str, Any], why: str) -> None:
    """``why``: the reason this person gets it, for the last line."""
    if not settings.smtp_host or not settings.mail_from:
        raise NotSentError("This installation of CloudPilot sends no e-mail yet.", final=True)
    letter = EmailMessage()
    # a name of a project may hold a line break: a header must not
    letter["Subject"] = " ".join(str(message["title"]).split())
    letter["From"], letter["To"] = settings.mail_from, address
    letter["Auto-Submitted"] = "auto-generated"
    where = f"{settings.frontend_url}/team"
    letter.set_content(f"{message['text']}\n\n{message['url']}\n\n{why} {where}")
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=TIMEOUT_S) as server:
            if settings.smtp_starttls:
                server.starttls(context=ssl.create_default_context())
            if settings.smtp_username:
                server.login(settings.smtp_username, settings.smtp_password or "")
            server.send_message(letter)
    except smtplib.SMTPRecipientsRefused as exc:
        raise NotSentError("The mail server refused this address.", final=True) from exc
    except (OSError, smtplib.SMTPException) as exc:
        raise NotSentError(f"The mail server did not take it ({type(exc).__name__}).") from exc


# ───────────────────────── Slack and webhooks ─────────────────────────
def slack_body(message: Mapping[str, Any]) -> dict[str, Any]:
    def plain(text: Any) -> str:
        # what Slack gives a meaning to: a name like <!channel> must not call everybody
        return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    title, text = plain(message["title"]), plain(message["text"])
    return {
        "text": title,  # what a notification of the phone shows
        "blocks": [
            {"type": "section", "text": {"type": "mrkdwn", "text": f"*{title}*\n{text}"}},
            {
                "type": "actions",
                "elements": [
                    {
                        "type": "button",
                        "text": {"type": "plain_text", "text": "Open CloudPilot"},
                        "url": message["url"],
                    }
                ],
            },
        ],
    }


def webhook_body(row: Notification) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "event": row.event,
        "at": row.created_at.isoformat(),
        **({"environment_id": str(row.environment_id)} if row.environment_id else {}),
        **row.message,
    }


def signature(key: str, body: bytes, at: int) -> dict[str, str]:
    """The receiver computes the same, so it knows who sent this and that it is new."""
    digest = hmac.new(key.encode(), f"{at}.".encode() + body, hashlib.sha256).hexdigest()
    return {"X-CloudPilot-Signature": f"t={at},v1={digest}"}


def _post(url: str, body: bytes, headers: dict[str, str]) -> None:
    """Only to public addresses, and never where an answer wants to send us."""
    sent = {"Content-Type": "application/json", "User-Agent": "CloudPilot", **headers}
    try:
        with httpx.Client(timeout=TIMEOUT_S, transport=PublicOnly(), trust_env=False) as http:
            answer = http.post(url, content=body, headers=sent)
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        raise NotSentError(f"It could not be reached ({type(exc).__name__}).") from exc
    if answer.is_success:
        return
    gone = answer.status_code in {401, 403, 404, 410}
    raise NotSentError(f"It answered with HTTP {answer.status_code}.", final=gone)


def new_key() -> str:
    return uuid.uuid4().hex + uuid.uuid4().hex
