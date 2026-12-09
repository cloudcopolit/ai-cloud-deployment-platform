"""Deterministic pricing from reviewed AWS On-Demand rate dimensions."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from urllib.parse import urlsplit

from cloudpilot_ai.aws.policy_rag import PolicyDoc
from cloudpilot_ai.contracts import (
    Component,
    ComponentType,
    CostEvidence,
    CostLine,
    PriceRateEvidence,
)

_UNIT_ALIASES = {
    "vCPU-Hours": frozenset({"vCPU-Hours", "vCPU-Hr", "Hrs", "hours"}),
    "GB-Hours": frozenset({"GB-Hours", "GB-Hours/hour", "GB-Hr", "Hrs", "hours"}),
    "Requests": frozenset({"Request", "Requests"}),
}


def _valid_rate(rate: PriceRateEvidence, *, region: str, unit: str) -> bool:
    try:
        timestamp = datetime.fromisoformat(rate.pricing_as_of)
        url = urlsplit(rate.source_url)
        return (
            rate.region == region
            and rate.unit in _UNIT_ALIASES.get(unit, {unit})
            and bool(re.fullmatch(r"[A-Z0-9]{16}", rate.sku))
            and rate.rate_code.startswith(rate.sku + ".")
            and timestamp.tzinfo is not None
            and timestamp <= datetime.now(UTC)
            and url.scheme == "https"
            and url.netloc == "pricing.us-east-1.amazonaws.com"
            and url.path.startswith("/offers/v1.0/aws/")
            and url.path.endswith("/index.json")
        )
    except ValueError:
        return False


def _quantity(comp: Component, key: str) -> Decimal | None:
    value = comp.config.get(key)
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    quantity = Decimal(str(value))
    return quantity if quantity.is_finite() and quantity >= 0 else None


def _spec(comp: Component) -> tuple[str, tuple[str, ...], dict[str, tuple[str, Decimal | None]]]:
    if comp.type == ComponentType.ECS_SERVICE:
        cpu = _quantity(comp, "cpu")
        memory = _quantity(comp, "memory")
        count = _quantity(comp, "desired_count")
        hours = _quantity(comp, "monthly_task_hours")
        inputs = {
            "cpu": cpu,
            "memory": memory,
            "desired_count": count,
            "monthly_task_hours": hours,
        }
        missing = tuple(key for key, value in inputs.items() if value is None)
        arch = str(comp.config.get("cpu_architecture") or "X86_64").lower()
        volume = count * hours if count is not None and hours is not None else None
        formula = "desired_count * task_hours * (vCPU * vCPU-hour rate + GB * GB-hour rate)"
        if (
            arch not in {"arm64", "x86_64"}
            or comp.config.get("capacity_provider") == "FARGATE_SPOT"
        ):
            return formula, (*missing, "supported On-Demand Fargate rate dimension"), {}
        return (
            formula,
            missing,
            {
                f"fargate_linux_{arch}_vcpu": (
                    "vCPU-Hours",
                    cpu * volume / 1024 if cpu is not None and volume is not None else None,
                ),
                f"fargate_linux_{arch}_gb": (
                    "GB-Hours",
                    memory * volume / 1024 if memory is not None and volume is not None else None,
                ),
            },
        )
    if comp.type == ComponentType.LAMBDA:
        requests = _quantity(comp, "monthly_requests")
        duration = _quantity(comp, "monthly_gb_seconds")
        formula = "monthly_requests * request rate + monthly_gb_seconds * GB-second rate"
        if comp.config.get("cpu_architecture") not in (None, "X86_64"):
            return formula, ("supported Lambda architecture rate dimensions",), {}
        inputs = {"monthly_requests": requests, "monthly_gb_seconds": duration}
        return (
            formula,
            tuple(key for key, value in inputs.items() if value is None),
            {
                "lambda_request": ("Requests", requests),
                "lambda_gb_second": ("Lambda-GB-Second", duration),
            },
        )
    return "sum(monthly usage * matching AWS unit rate)", ("service-specific billing model",), {}


def ground_cost_line(
    comp: Component,
    *,
    region: str,
    retrieved_docs: list[PolicyDoc],
    rate_catalog: dict[str, PriceRateEvidence],
) -> CostLine:
    design = next(
        (
            doc.provenance.chunk_id
            for doc in retrieved_docs
            if doc.provenance and doc.provenance.service == comp.type.value
        ),
        None,
    )
    formula, missing, dimensions = _spec(comp)
    required = list(missing)
    if design is None:
        required.append("retrieved design chunk for " + comp.type.value)
    entries: list[PriceRateEvidence] = []
    total = Decimal(0)
    for dimension, (unit, quantity) in dimensions.items():
        rate = rate_catalog.get(dimension)
        if rate is None or not _valid_rate(rate, region=region, unit=unit):
            required.append("verified AWS rate: " + dimension)
            continue
        entries.append(rate)
        if rate.upper_quantity is not None:
            prior = _quantity(comp, "account_prior_tier_usage_gb_seconds")
            if dimension != "lambda_gb_second":
                required.append("unsupported tiered dimension: " + dimension)
            elif prior is None:
                required.append("account_prior_tier_usage_gb_seconds")
            elif quantity is not None and prior + quantity > Decimal(str(rate.upper_quantity)):
                required.append("Lambda usage crosses first tier; full tier schedule required")
        if quantity is not None:
            total += quantity * Decimal(str(rate.usd_per_unit))
    if len({entry.rate_code for entry in entries}) != len(entries):
        required.append("distinct rate codes for each billing dimension")
    amount = 0.0 if required else float(total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    return CostLine(
        component_id=comp.id,
        monthly_usd=amount,
        basis="Verified On-Demand charge model" if not required else "Unknown charge; excluded",
        pricing_source="fallback" if required else "price_table",
        grounding=CostEvidence(
            status="unknown" if required else "verified",
            design_chunk_id=design,
            rates=entries,
            formula=formula,
            missing_inputs=required,
        ),
    )


def rate_from_aws_price_list(
    data: bytes,
    *,
    source_url: str,
    expected_sha256: str,
    region: str,
    sku: str,
    rate_code: str,
    unit: str,
    expected_attributes: dict[str, str],
    as_of: datetime,
    allow_first_tier: bool = False,
) -> PriceRateEvidence:
    """Read one reviewed On-Demand billing dimension from a pinned AWS offer file."""
    import hashlib
    import json

    if hashlib.sha256(data).hexdigest() != expected_sha256:
        raise ValueError("Price List snapshot digest mismatch")
    catalog = json.loads(data)
    product = catalog["products"][sku]
    attrs = product["attributes"]
    if (
        attrs.get("regionCode") != region
        or not expected_attributes
        or any(attrs.get(key) != value for key, value in expected_attributes.items())
    ):
        raise ValueError("Price List product attributes do not match the reviewed dimension")
    candidates = []
    for term in catalog["terms"]["OnDemand"][sku].values():
        dimension = term["priceDimensions"].get(rate_code)
        if dimension is not None and datetime.fromisoformat(term["effectiveDate"]) <= as_of:
            candidates.append((term["effectiveDate"], dimension))
    if len(candidates) != 1:
        raise ValueError("No unique effective AWS On-Demand rate dimension")
    effective_date, item = candidates[0]
    if (
        item["beginRange"] != "0"
        or item["unit"] != unit
        or (item["endRange"] != "Inf" and not allow_first_tier)
    ):
        raise ValueError("Tiered or mismatched pricing requires a dedicated billing model")
    rate = PriceRateEvidence(
        region=region,
        sku=sku,
        rate_code=rate_code,
        unit=unit,
        pricing_as_of=effective_date,
        source_url=source_url,
        usd_per_unit=float(item["pricePerUnit"]["USD"]),
        upper_quantity=None if item["endRange"] == "Inf" else float(item["endRange"]),
        snapshot_sha256=expected_sha256,
    )
    if not _valid_rate(rate, region=region, unit=unit):
        raise ValueError("Invalid AWS pricing provenance")
    return rate
