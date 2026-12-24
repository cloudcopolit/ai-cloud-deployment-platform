"""Limits of the customer's account that a plan would run into, found before it is applied."""

from __future__ import annotations

from typing import Any

from botocore.exceptions import ClientError

from app.deploy.aws import client
from app.deploy.policy import Check

VPC_QUOTA = "L-F678F1CE"  # "VPCs per Region"
VPC_DEFAULT = 5
VCPU_QUOTA = "L-3032A538"  # "Fargate On-Demand vCPU resource count"
VCPU_DEFAULT = 6  # what new accounts start with


def network_room(session: Any, plan: dict[str, Any], region: str) -> Check | None:
    """Every environment with servers gets its own network, and AWS allows five per region until
    somebody asks for more. None: this plan makes none."""
    makes_one = any(
        rc["type"] == "aws_vpc" and rc["change"]["actions"] == ["create"]
        for rc in plan.get("resource_changes", [])
    )
    if not makes_one:
        return None
    used = len(client(session, "ec2").describe_vpcs(MaxResults=1000)["Vpcs"])
    allowed = int(_allowed(session, "vpc", VPC_QUOTA, VPC_DEFAULT))
    if used < allowed:
        return Check("network_quota", True, f"{used} of {allowed} networks are in use in {region}.")
    return Check(
        "network_quota",
        False,
        f"The AWS account already has {used} networks in {region} and may have {allowed}. Ask AWS "
        "for more (Service Quotas, “VPCs per Region”), remove one you do not use, or use another "
        "region.",
    )


def compute_room(session: Any, variables: dict[str, Any], region: str) -> Check | None:
    """The least copies of every service together, against what the account may run at once. An
    application of many containers meets this limit first, and ECS says nothing about it: copies
    just do not start."""
    services = (variables.get("services") or {}).values()
    needed = sum(s["cpu"] * s["min_tasks"] for s in services if not s.get("job")) / 1024
    if needed <= VCPU_DEFAULT / 2:  # no account has less, so there is nothing to ask
        return None
    allowed = _allowed(session, "fargate", VCPU_QUOTA, VCPU_DEFAULT)
    if needed <= allowed:
        return Check(
            "compute_quota",
            True,
            f"All copies together need {needed:g} of the {allowed:g} vCPU the account may run in "
            f"{region}.",
        )
    return Check(
        "compute_quota",
        False,
        f"All copies together need {needed:g} vCPU, and the AWS account may run {allowed:g} at "
        f"once in {region}. Ask AWS for more (Service Quotas, “Fargate On-Demand vCPU resource "
        "count”; it costs nothing), or run fewer or smaller copies.",
    )


def _allowed(session: Any, service: str, quota: str, default: float) -> float:
    try:
        answer = client(session, "service-quotas").get_service_quota(
            ServiceCode=service, QuotaCode=quota
        )
        return float(answer["Quota"]["Value"])
    except ClientError:  # the role may not ask, or the quota was never changed
        return default
