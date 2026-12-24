"""Deterministic checks before a deployment is queued: everything that can be known without AWS
is reported at once, with what to do about it."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from cloudpilot_ai.architecture.many import SETUP
from cloudpilot_ai.architecture.pricing import PriceTableMissing, load_prices
from cloudpilot_ai.automation import WEB_APP, unsupported_parts
from cloudpilot_ai.contracts import AnalysisReport, ArchitecturePlan, ComponentType
from cloudpilot_ai.deployment.stack_inputs import is_one_of_many, part, parts

from app.core.config import settings as platform
from app.deploy.onboarding import ALARMS_SINCE, MANY_SINCE
from app.deploy.wiring import mixed_secrets
from app.models import AWSAccount, EnvironmentVariable, Server
from app.modules.environments.settings import EnvironmentSettings
from app.modules.environments.suggestions import (
    CACHE_FACTS,
    DATABASE_FACTS,
    DATABASE_SECRETS,
    KNOWN_FACTS,
    REFERENCE,
)

SILENT_AFTER = timedelta(minutes=5)


@dataclass(frozen=True)
class Finding:
    code: str
    message: str


def check_account(account: AWSAccount | None) -> list[Finding]:
    if account is None:
        return [Finding("NO_PLACE", "Choose an AWS account or a server for this environment.")]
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


def check_server(server: Server) -> list[Finding]:
    if server.status != "ACTIVE" or server.facts is None:
        return [Finding("SERVER_NOT_CONNECTED", "Install the agent on the server first.")]
    if server.last_seen_at is None or datetime.now(UTC) - server.last_seen_at > SILENT_AFTER:
        return [
            Finding(
                "SERVER_SILENT",
                f"{server.name} has not been heard of for a while. Check that it runs and that "
                "the service cloudpilot-agent is started.",
            )
        ]
    return []


def check_alarms(settings: EnvironmentSettings, account: AWSAccount | None) -> list[Finding]:
    """Alarms live in the customer's account and call us, so both sides have to be ready."""
    if account is None or not settings.alerts.resources:
        return []
    if not platform.api_url.startswith("https://"):
        return [
            Finding(
                "ALARMS_NOT_POSSIBLE",
                "This installation of CloudPilot has no public address that AWS could call. Turn "
                "off the alerts about processor, memory, storage and errors.",
            )
        ]
    if (account.onboarding_version or 0) < ALARMS_SINCE:
        return [
            Finding(
                "ONBOARDING_OUTDATED",
                "CloudPilot's role in your AWS account is older than the alarms you turned on. "
                "Update the CloudPilot stack there with the current template, then check the "
                "connection under AWS accounts.",
            )
        ]
    return []


def check_architecture(plan: ArchitecturePlan) -> list[Finding]:
    """The stack deploys files, services, workers, one database and one cache. A plan with other
    parts is priced and drawn, but deploying it would silently leave something out."""
    if plan.archetype != WEB_APP:
        return [
            Finding(
                "NOT_AUTOMATED",
                "CloudPilot cannot deploy this architecture by itself yet. If the analysis asked "
                "a question, answer it and design the architecture again.",
            )
        ]
    parts = unsupported_parts(plan)
    if parts or not plan.automated:
        return [
            Finding(
                "UNSUPPORTED_PARTS",
                f"The design has parts CloudPilot cannot deploy yet: {', '.join(parts)}. Remove "
                "them, or go back to the version before.",
            )
        ]
    return []


def check_fit(plan: ArchitecturePlan, report: AnalysisReport) -> list[Finding]:
    """The commit has every part of the repository the design runs."""
    known = {service.name for service in report.services}
    if report.topology is not None:  # data stores and the setup of the databases are no services
        known |= {w.name for w in report.topology.workloads} | {SETUP}
    lost = sorted({c.serves_service for c in plan.components if c.serves_service} - known)
    if not lost:
        return []
    return [
        Finding(
            "DESIGN_DOES_NOT_FIT",
            f"This commit has no {', '.join(lost)}, which the design runs. Design the "
            "architecture again from this commit.",
        )
    ]


def check_many(
    plan: ArchitecturePlan,
    variables: Sequence[EnvironmentVariable],
    account: AWSAccount | None,
    *,
    on_server: bool,
) -> list[Finding]:
    """An application of many containers needs more of the place it goes to."""
    if not any(is_one_of_many(c) for c in parts(plan, ComponentType.ECS_SERVICE)):
        return []
    if on_server:
        return [
            Finding(
                "MANY_ON_A_SERVER",
                "CloudPilot runs an application of many containers on AWS; on a server of your own "
                "it cannot do that yet. Choose an AWS account for this environment.",
            )
        ]
    findings = []
    if account is not None and (account.onboarding_version or 0) < MANY_SINCE:
        findings.append(
            Finding(
                "ONBOARDING_OUTDATED",
                "CloudPilot's role in your AWS account is older than applications of many "
                "containers. Update the CloudPilot stack there with the current template, then "
                "check the connection under AWS accounts.",
            )
        )
    secrets = {v.name for v in variables if v.kind == "secret"}
    for container, name in mixed_secrets(plan, secrets):
        findings.append(
            Finding(
                "SECRET_INSIDE_A_TEXT",
                f"{name} of {container} puts a secret of yours into a longer text, which AWS "
                f"cannot do. Add {name} itself as a secret, with the whole text as its value.",
            )
        )
    return findings


def check_references(
    values: Mapping[str, str], plan: ArchitecturePlan, *, on_server: bool
) -> list[Finding]:
    """A value like {{DB_HOST}} needs a database of ours, or the application would get the text."""
    findings = []
    for name, value in values.items():
        used = set(REFERENCE.findall(value)) & KNOWN_FACTS
        absent: set[str] = set()
        if not part(plan, ComponentType.RDS):
            absent |= used & (DATABASE_FACTS | DATABASE_SECRETS)
        if not part(plan, ComponentType.ELASTICACHE):
            absent |= used & CACHE_FACTS
        if used and on_server:
            message = (
                f"{name} names {{{{{min(used)}}}}}. On your own server a value cannot do that yet: "
                "write the value itself."
            )
        elif absent:
            message = (
                f"{name} names {{{{{min(absent)}}}}}, and this design has nothing CloudPilot runs "
                "for it. Write the value itself."
            )
        else:
            continue
        findings.append(Finding("UNKNOWN_REFERENCE", message))
    return findings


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
