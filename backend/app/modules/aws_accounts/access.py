"""Short sessions in a customer's account for one purpose, used by the API. The deploy runner is
the only part of CloudPilot that uses the role's full permissions (ADR-028)."""

from __future__ import annotations

import time
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from app.core.errors import BadRequest, ServiceUnavailable, UpstreamError
from app.deploy import aws
from app.models import AWSAccount


def require_deploy() -> None:
    if not aws.deploy_enabled():
        raise ServiceUnavailable(
            "Deployments are disabled: CloudPilot's AWS identity (CLOUDPILOT_AWS_*) is not "
            "configured. No AWS call was made."
        )


def customer_session(
    account: AWSAccount | None,
    *,
    purpose: str,
    actions: list[str],
    resources: list[str],
    duration_s: int = 900,
) -> Any:
    """A session that can do ``actions`` on ``resources`` and nothing else."""
    require_deploy()
    if account is None:
        raise BadRequest("Choose an AWS account for this environment first.")
    if account.status != "ACTIVE":
        raise BadRequest("The AWS account is not active: verify the connection first.")
    try:
        credentials = aws.assume(
            account.role_arn or "",
            external_id=account.external_id,
            session_name=f"cp-{purpose}-{account.id.hex[:8]}-{int(time.time())}",
            duration_s=duration_s,
            policy=aws.narrow(actions, resources),
        )
    except (ClientError, BotoCoreError) as exc:
        raise UpstreamError("AWS refused CloudPilot's role; verify the connection.") from exc
    return aws.session_for(credentials, account.default_region)
