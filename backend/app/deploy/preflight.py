"""Deterministic checks before a deployment is queued: everything that can be known without AWS
is reported at once, with what to do about it."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from cloudpilot_ai.architecture.pricing import PriceTableMissing, load_prices
from cloudpilot_ai.automation import WEB_APP, unsupported_parts
from cloudpilot_ai.contracts import ArchitecturePlan

from app.models import AWSAccount
from app.modules.environments.settings import EnvironmentSettings


@dataclass(frozen=True)
class Finding:
    code: str
    message: str


def check_account(account: AWSAccount | None) -> list[Finding]:
    if account is None:
        return [Finding("NO_AWS_ACCOUNT", "Choose an AWS account for this environment.")]
    if account.status != "ACTIVE":
        return [
            Finding("AWS_ACCOUNT_NOT_ACTIVE", "Verify the connection to the AWS account first.")
        ]
    try:
        load_prices(account.default_region)
    except PriceTableMissing:
        return [
            Finding(
                "REGION_NOT_SUPPORTED",
                f"CloudPilot has no prices for {account.default_region} yet, so it cannot keep "
                "to a budget there.",
            )
        ]
    return []


def check_architecture(plan: dict[str, Any]) -> list[Finding]:
    """The stack deploys one HTTP service and at most one database. A plan with more parts is
    priced and drawn, but deploying it would silently leave something out."""
    if plan.get("archetype") != WEB_APP:
        return [
            Finding(
                "NOT_AUTOMATED",
                "CloudPilot cannot deploy this architecture by itself yet. If the analysis asked "
                "a question, answer it and design the architecture again.",
            )
        ]
    parts = unsupported_parts(ArchitecturePlan.model_validate(plan, strict=False))
    if parts or not plan.get("automated"):
        return [
            Finding(
                "UNSUPPORTED_PARTS",
                f"The design has parts CloudPilot cannot deploy yet: {', '.join(parts)}. Remove "
                "them, or go back to the version before.",
            )
        ]
    return []


def check_environment(settings: EnvironmentSettings, missing: Sequence[str]) -> list[Finding]:
    findings = []
    if settings.access == "private" and not settings.allowed_cidrs:
        findings.append(
            Finding(
                "NO_ALLOWED_ADDRESSES",
                "The environment is private and nobody is on its list. Add your IP address, or "
                "open it to everyone.",
            )
        )
    if missing:
        findings.append(
            Finding(
                "MISSING_VARIABLES",
                f"The code reads {', '.join(missing)}, which have no value here. Add them, or "
                "deploy without them if the application does not need them.",
            )
        )
    return findings
