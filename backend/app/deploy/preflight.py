"""Deterministic checks that run before a deployment enters the runner queue."""

from __future__ import annotations

import ipaddress
import re
from typing import Any

ENVIRONMENTS = frozenset({"development", "staging", "production"})
IMAGE_DIGEST = re.compile(r"^[a-z0-9][a-z0-9._/:-]{0,250}@sha256:[0-9a-f]{64}$")


def _invalid_ingress_cidrs(ingress_cidrs: list[str]) -> list[str]:
    bad: list[str] = []
    for raw in ingress_cidrs:
        try:
            net = ipaddress.ip_network(raw.strip(), strict=False)
        except ValueError:
            bad.append(raw)
            continue
        if net.version != 4 or net.prefixlen < 16:
            bad.append(raw)
    return bad


def validate_deployment_request(
    plan: dict[str, Any],
    *,
    environment: str,
    account_region: str,
    image_uri: str,
    ingress_cidrs: list[str],
    aws_account_id: str | None = None,
) -> list[str]:
    """Return blocking preflight findings without making AWS calls."""
    findings: list[str] = []
    if environment not in ENVIRONMENTS:
        findings.append("environment must be development, staging, or production")
    if plan.get("region") != account_region:
        findings.append("architecture region does not match the target AWS account region")
    if not IMAGE_DIGEST.fullmatch(image_uri):
        findings.append("image_uri must be an immutable sha256 image digest")
    elif aws_account_id is not None:
        expected_prefix = f"{aws_account_id}.dkr.ecr.{account_region}.amazonaws.com/"
        if not image_uri.startswith(expected_prefix):
            findings.append(
                "image_uri must belong to the target AWS account's ECR registry "
                "in the target region"
            )
    if not ingress_cidrs:
        findings.append("at least one ingress CIDR is required")
    elif _invalid_ingress_cidrs(ingress_cidrs):
        findings.append(
            "ingress_cidrs must contain only IPv4 CIDRs no wider than /16 (0.0.0.0/0 is disallowed)"
        )
    if not plan.get("automated"):
        findings.append("architecture is not an automated, module-backed deployment")
    components = {str(item.get("type")) for item in plan.get("components", [])}
    missing = sorted({"ecs_service", "rds"} - components)
    if missing:
        findings.append(f"automated container-postgres deployment is missing: {', '.join(missing)}")
    return findings
