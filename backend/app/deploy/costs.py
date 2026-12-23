"""What our resources really cost in a customer's account, read once a day where the team turned
that on (ADR-071). AWS counts per day and per tag; what it says replaces what the plan estimated,
in the days that are not invoiced yet."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.core.errors import CloudPilotError
from app.deploy.aws import client
from app.deploy.onboarding import COSTS_SINCE
from app.models import AWSAccount, Invoice, UsageDay
from app.modules.aws_accounts.access import customer_session

logger = logging.getLogger("cloudpilot.deploy")
EVERY = timedelta(hours=24)
# AWS changes the numbers of the last days for a while
DAYS_BACK = 5
TAG = "cloudpilot:environment-id"
NOT_ACTIVE = (
    f"AWS does not count by our tag yet. Turn on {TAG} under Billing, Cost allocation tags; it "
    "appears there a day after the first deployment. Until then the estimate of the plan counts."
)
OLD_ROLE = "The connection is from before costs could be read. Update its stack in AWS first."


def step(db: Session) -> bool:
    """One account whose costs are due."""
    account = db.scalar(
        select(AWSAccount)
        .where(
            AWSAccount.reads_costs,
            AWSAccount.status == "ACTIVE",
            or_(
                AWSAccount.costs_read_at.is_(None),
                AWSAccount.costs_read_at < datetime.now(UTC) - EVERY,
            ),
        )
        .order_by(AWSAccount.costs_read_at.nulls_first())
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if account is None:
        db.rollback()
        return False
    # noted first: every question costs the customer a cent, also one that fails
    account.costs_read_at = datetime.now(UTC)
    db.commit()
    account.costs_error = _read(db, account)
    db.commit()
    return True


def _read(db: Session, account: AWSAccount) -> str | None:
    """Returns why it did not work."""
    if (account.onboarding_version or 0) < COSTS_SINCE:
        return OLD_ROLE
    today = datetime.now(UTC).date()
    try:
        session = customer_session(
            account, purpose="costs", actions=["ce:GetCostAndUsage"], resources=["*"]
        )
        answer = _ask(session, today - timedelta(days=DAYS_BACK), today)
    except CloudPilotError as exc:
        return exc.message[:300]
    except (ClientError, BotoCoreError) as exc:
        logger.warning("costs_not_read", extra={"context": {"error": type(exc).__name__}})
        return "AWS did not give the costs. The next try is tomorrow."
    found = _by_environment(answer)
    if not found:
        return NOT_ACTIVE
    _store(db, account.team_id, found)
    return None


def _ask(session: Any, first: date, after: date) -> list[dict[str, Any]]:
    """``after`` is the first day that is not asked for. There is one place for costs, whatever the
    region of the resources."""
    ce = client(session, "ce", region="us-east-1")
    days: list[dict[str, Any]] = []
    token: dict[str, str] = {}
    for _ in range(10):
        page = ce.get_cost_and_usage(
            TimePeriod={"Start": first.isoformat(), "End": after.isoformat()},
            Granularity="DAILY",
            Metrics=["UnblendedCost"],
            Filter={"Tags": {"Key": "cloudpilot:managed-by", "Values": ["cloudpilot"]}},
            GroupBy=[{"Type": "TAG", "Key": TAG}],
            **token,
        )
        days += page["ResultsByTime"]
        if not page.get("NextPageToken"):
            break
        token = {"NextPageToken": page["NextPageToken"]}
    return days


def _by_environment(days: list[dict[str, Any]]) -> dict[tuple[date, uuid.UUID], Decimal]:
    found: dict[tuple[date, uuid.UUID], Decimal] = {}
    for one in days:
        day = date.fromisoformat(one["TimePeriod"]["Start"])
        for group in one.get("Groups", []):
            # "cloudpilot:environment-id$<id>"; nothing after the $ is what has no tag
            _, _, value = str(group["Keys"][0]).partition("$")
            cost = group["Metrics"]["UnblendedCost"]
            try:
                environment_id = uuid.UUID(value)
            except ValueError:
                continue
            if cost["Unit"] == "USD":
                found[(day, environment_id)] = max(Decimal(0), Decimal(cost["Amount"]))
    return found


def _store(db: Session, team_id: uuid.UUID, found: dict[tuple[date, uuid.UUID], Decimal]) -> None:
    invoiced = db.scalar(
        select(func.max(Invoice.period_end)).where(
            Invoice.team_id == team_id, Invoice.status != "VOID"
        )
    )
    for (day, environment_id), usd in found.items():
        if invoiced is not None and day <= invoiced:
            continue
        db.execute(
            update(UsageDay)
            .where(
                # only of this team: a tag in the account can say anything
                UsageDay.team_id == team_id,
                UsageDay.environment_id == environment_id,
                UsageDay.day == day,
            )
            .values(quantity=usd, basis="aws")
        )
