"""Limits of the customer's account that a plan would run into, found before it is applied."""

from __future__ import annotations

from typing import Any

from botocore.exceptions import ClientError

from app.deploy.aws import client
from app.deploy.policy import Check

VPC_QUOTA = "L-F678F1CE"  # "VPCs per Region"
VPC_DEFAULT = 5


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
    try:
        quota = client(session, "service-quotas").get_service_quota(
            ServiceCode="vpc", QuotaCode=VPC_QUOTA
        )["Quota"]
        allowed = int(quota["Value"])
    except ClientError:  # the role may not ask, or the quota was never changed
        allowed = VPC_DEFAULT
    if used < allowed:
        return Check("network_quota", True, f"{used} of {allowed} networks are in use in {region}.")
    return Check(
        "network_quota",
        False,
        f"The AWS account already has {used} networks in {region} and may have {allowed}. Ask AWS "
        "for more (Service Quotas, “VPCs per Region”), remove one you do not use, or use another "
        "region.",
    )
