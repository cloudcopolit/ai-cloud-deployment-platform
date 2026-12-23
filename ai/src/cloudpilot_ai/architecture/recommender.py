"""Phase 2: General AWS Architecture Recommender built on existing contracts & price tables."""

from __future__ import annotations

import logging
import math
import re
from typing import TYPE_CHECKING, Literal
from uuid import UUID

from pydantic import Field

from cloudpilot_ai.architecture.grounded_cost import ground_cost_line
from cloudpilot_ai.architecture.presets import ENGINE_VERSIONS
from cloudpilot_ai.automation import WEB_APP, WEB_APP_PARTS
from cloudpilot_ai.aws.doc_ingestor import app_runner_policy_cards
from cloudpilot_ai.aws.policy_rag import retrieve_policies
from cloudpilot_ai.aws.vector_rag import (
    ChromaPolicyVectorStore,
    citation_ids,
    retrieve_policies_hybrid,
)
from cloudpilot_ai.contracts import (
    AnalysisReport,
    ArchitecturePlan,
    Assumption,
    Component,
    ComponentType,
    CostEstimate,
    CostLine,
    DetectedService,
    Finding,
    Impact,
    PriceRateEvidence,
    SecurityDesign,
    ServiceType,
    Severity,
    Strict,
    WorkloadProfile,
)
from cloudpilot_ai.verification.architecture_guardrails import verify_architecture_guardrails
from cloudpilot_ai.words import counted

if TYPE_CHECKING:
    from cloudpilot_ai.architecture.pricing import PriceTable
    from cloudpilot_ai.ports import LLMGateway


_FARGATE_VALID_TIERS: tuple[tuple[int, tuple[int, ...]], ...] = (
    (256, (512, 1024, 2048)),
    (512, (1024, 2048, 3072, 4096)),
    (1024, (2048, 3072, 4096, 5120, 6144, 7168, 8192)),
    (2048, tuple(range(4096, 16385, 1024))),
    (4096, tuple(range(8192, 30721, 1024))),
)

# (base_cpu_units, base_memory_mib, sustainable_rps_per_vcpu)
_RUNTIME_BASELINES: dict[str, tuple[int, int, float]] = {
    "go": (256, 512, 400.0),
    "golang": (256, 512, 400.0),
    "rust": (256, 512, 450.0),
    "c": (256, 512, 400.0),
    "cpp": (256, 512, 400.0),
    "python": (256, 512, 150.0),
    "ruby": (256, 512, 120.0),
    "php": (256, 512, 140.0),
    "elixir": (256, 512, 250.0),
    "typescript": (512, 1024, 150.0),
    "javascript": (512, 1024, 150.0),
    "node": (512, 1024, 150.0),
    "nodejs": (512, 1024, 150.0),
    "java": (1024, 2048, 120.0),
    "kotlin": (1024, 2048, 120.0),
    "scala": (1024, 2048, 120.0),
    "csharp": (1024, 2048, 140.0),
    "dotnet": (1024, 2048, 140.0),
}

_ML_STACK_SIGNALS = frozenset({"torch", "pytorch", "tensorflow", "transformers", "onnxruntime"})
_HEAVY_STACK_SIGNALS = frozenset(
    {
        "next",
        "nextjs",
        "nuxt",
        "remix",
        "prisma",
        "bullmq",
        "celery",
        "clickhouse",
        "kafka",
        "elasticsearch",
    }
)


def _snap_to_fargate_tier(target_cpu: int, target_mem: int) -> tuple[int, int]:
    """Snap raw CPU units and MiB memory to the smallest valid AWS Fargate combination."""
    for cpu, mem_options in _FARGATE_VALID_TIERS:
        if cpu < target_cpu:
            continue
        for mem in mem_options:
            if mem >= target_mem:
                return cpu, mem
    raise ValueError(
        f"Requested Fargate capacity ({target_cpu} CPU / {target_mem} MiB) exceeds the maximum "
        "supported AWS Fargate task tier (4096 CPU / 30720 MiB); increase max_capacity or use "
        "EC2/EKS."
    )


def _calculate_fargate_sizing(
    svc: DetectedService,
    report: AnalysisReport,
    workload_profile: WorkloadProfile | None,
    *,
    max_capacity: int,
) -> tuple[int, int, str]:
    """Compute valid AWS Fargate (cpu, memory_mib, rationale) from service and load."""
    lang_key = (svc.language or "").strip().lower()
    base_cpu, base_mem, rps_per_vcpu = _RUNTIME_BASELINES.get(lang_key, (256, 512, 150.0))
    factors: list[str] = [f"{lang_key or 'container'} runtime ({base_cpu} CPU/{base_mem} MiB)"]

    add_cpu = 0
    add_mem = 0
    is_worker = svc.service_type in {ServiceType.WORKER, ServiceType.CRON} or (
        "worker" in svc.name.lower()
    )
    if is_worker:
        add_cpu += 256
        add_mem += 512
        factors.append("worker role (+256 CPU/+512 MiB)")

    stack_tokens = {
        *(f.name.lower() for f in report.frameworks),
        *(d.name.lower() for d in report.dependencies),
        *(ds.engine.lower() for ds in report.data_stores),
    }
    ml_hits = sorted(t for t in _ML_STACK_SIGNALS if any(t in tok for tok in stack_tokens))
    heavy_hits = sorted(t for t in _HEAVY_STACK_SIGNALS if any(t in tok for tok in stack_tokens))
    if ml_hits:
        add_cpu += 1024
        add_mem += 2048
        factors.append(f"ML stack ({', '.join(ml_hits[:2])}: +1024 CPU/+2048 MiB)")
    elif heavy_hits:
        add_cpu += 256
        add_mem += 512
        factors.append(f"heavy stack ({', '.join(heavy_hits[:3])}: +256 CPU/+512 MiB)")

    workload_cpu = 0
    workload_mem = 0
    if workload_profile is not None:
        avg_rps = (
            workload_profile.expected_users * workload_profile.avg_requests_per_user_per_day
        ) / 86_400.0
        peak_rps = avg_rps * workload_profile.peak_to_avg_ratio
        per_task_peak_rps = peak_rps / max(1, max_capacity)
        # Keep 30% headroom (70% target CPU utilization) before autoscaling/throttling.
        required_vcpu = per_task_peak_rps / (rps_per_vcpu * 0.70)
        workload_cpu = math.ceil(required_vcpu * 1024)
        workload_mem = workload_cpu * 2
        if workload_cpu > base_cpu + add_cpu:
            factors.append(f"peak load ({peak_rps:.1f} RPS across {max_capacity} max tasks)")

    cpu_val, mem_val = _snap_to_fargate_tier(
        max(base_cpu + add_cpu, workload_cpu),
        max(base_mem + add_mem, workload_mem),
    )
    vcpu_str = f"{cpu_val / 1024:.2f}".rstrip("0").rstrip(".")
    rationale = (
        f"ECS Fargate service running {svc.name} ({svc.language or 'container'}): "
        f"{cpu_val} CPU ({vcpu_str} vCPU) / {mem_val} MiB from {' + '.join(factors)}."
    )
    return cpu_val, mem_val, rationale[:500]


# Fallback monthly USD rates ONLY for genuinely unpriced components (VPC is $0 by AWS design).
_FALLBACK_UNIT_PRICES: dict[ComponentType, tuple[float, str]] = {
    ComponentType.VPC: (0.0, "VPC, subnets, and route tables carry no base hourly charge"),
    ComponentType.OTHER: (7.59, "1 t4g.micro EC2/custom compute baseline x 730h (fallback)"),
}


class ArchitectureRefinement(Strict):
    """Optional LLM refinement output for rationales or missing non-secret config hints."""

    additional_assumptions: list[str] = Field(default_factory=list)
    rationale_overrides: dict[str, str] = Field(default_factory=dict)


class ComputeOption(Strict):
    """Evaluated AWS compute option (Lambda, App Runner, ECS Fargate, or EC2+Ansible)."""

    service: Literal[
        "aws_lambda", "aws_app_runner", "aws_ecs_fargate", "aws_ec2_ansible", "aws_ecs_express"
    ]
    estimated_monthly_usd: float | None = None
    missing_cost_inputs: list[str] = Field(default_factory=list)
    fit_score: float = Field(ge=0.0, le=1.0)
    pros: list[str]
    cons: list[str]


class ComputeComparison(Strict):
    """Serverless vs. Container vs. VM trade-off analysis with explicit winner rationale."""

    recommended_service: Literal[
        "aws_lambda", "aws_app_runner", "aws_ecs_fargate", "aws_ec2_ansible", "aws_ecs_express"
    ]
    why_better: str
    policy_citations: list[str]
    options: list[ComputeOption]


def recommend_compute_options(
    report: AnalysisReport,
    *,
    workload_profile: WorkloadProfile | None = None,
    existing_apprunner_customer: bool = False,
    ecs_express_eligible: bool = False,
) -> ComputeComparison:
    """Compare AWS Lambda, App Runner, ECS Fargate, and EC2+Ansible and explain which is best."""
    users = workload_profile.expected_users if workload_profile else 1000
    peak_ratio = workload_profile.peak_to_avg_ratio if workload_profile else 3.0
    has_rds = any(d.engine in {"postgresql", "mysql", "mariadb"} for d in report.data_stores)
    langs = {lang.name.lower() for lang in report.languages}
    has_jvm = any(lang in langs for lang in ("java", "kotlin", "scala"))
    method = report.recommendation.method if report.recommendation else "container"

    lambda_score = 0.92 if (users < 1000 and not has_jvm and method != "static_site") else 0.55
    if has_rds and users >= 1000:
        lambda_score -= 0.15
    apprunner_score = 0.91 if (not has_rds and not has_jvm and 1000 <= users <= 25_000) else 0.62
    fargate_score = (
        0.90 if (has_rds or has_jvm or users > 25_000) else (0.82 if users >= 1000 else 0.68)
    )
    ec2_score = 0.45

    options = [
        ComputeOption(
            service="aws_lambda",
            missing_cost_inputs=["monthly requests", "GB-seconds", "AWS rates"],
            fit_score=round(lambda_score, 2),
            pros=["Zero idle cost ($0 when unused)", "Instant event/HTTP scaling"],
            cons=["Cold starts for JVM/large containers", "RDS connection pooling overhead"],
        ),
        ComputeOption(
            service="aws_app_runner",
            missing_cost_inputs=["provisioned and active capacity", "AWS rates"],
            fit_score=round(apprunner_score, 2),
            pros=["Managed container HTTPS endpoint with zero ALB/ECS boilerplate"],
            cons=["Less flexible private-subnet VPC & multi-service orchestration than ECS"],
        ),
        ComputeOption(
            service="aws_ecs_fargate",
            missing_cost_inputs=["task count", "task hours", "vCPU", "memory", "AWS rates"],
            fit_score=round(fargate_score, 2),
            pros=["Full VPC/ALB/RDS private networking", "No cold starts", "Auto-scaling"],
            cons=["Continuous baseline task cost even at 0 traffic"],
        ),
        ComputeOption(
            service="aws_ec2_ansible",
            missing_cost_inputs=["instance type", "instance hours", "storage", "AWS rates"],
            fit_score=round(ec2_score, 2),
            pros=["Full OS control via idempotent Ansible playbooks"],
            cons=["Requires OS patching and manual HA management"],
        ),
    ]
    if not existing_apprunner_customer:
        options = [option for option in options if option.service != "aws_app_runner"]
    if ecs_express_eligible and not has_rds and method == "container":
        options.append(
            ComputeOption(
                service="aws_ecs_express",
                fit_score=0.91,
                missing_cost_inputs=["Fargate task usage", "load balancer usage", "AWS rates"],
                pros=["Managed Fargate service and application load balancer"],
                cons=["Requires confirmed ECS Express Mode prerequisites"],
            )
        )
    docs = retrieve_policies_hybrid([], query="serverless Lambda Fargate compute", mode="bm25")
    eligibility_docs = [
        doc
        for doc in app_runner_policy_cards()
        if (doc.policy_id == "CP.APPRUNNER.EXISTING_CUSTOMER" and existing_apprunner_customer)
        or (doc.policy_id == "CP.ECS.EXPRESS_ELIGIBILITY" and ecs_express_eligible)
    ]
    retrieved_ids = {cid for doc in [*docs, *eligibility_docs] for cid in citation_ids(doc)}
    best = max(options, key=lambda o: o.fit_score)
    if best.service == "aws_lambda":
        why = (
            f"AWS Lambda is best for {users:,} users ({peak_ratio}x peak) because pay-per-request "
            "execution avoids idle 24/7 Fargate/EC2 costs [WAF-COST-01] [SLS-CMP-01]."
        )
    elif best.service == "aws_app_runner":
        why = (
            f"AWS App Runner is best for {users:,} stateless container users because it eliminates "
            "ALB/VPC boilerplate for an eligible existing customer "
            "[CP.APPRUNNER.EXISTING_CUSTOMER]."
        )
    elif best.service == "aws_ecs_express":
        why = (
            "ECS Express Mode fits the eligible stateless container workload "
            "[CP.ECS.EXPRESS_ELIGIBILITY]."
        )
    else:
        why = (
            f"AWS ECS Fargate is best for {users:,} users with persistent RDS/VPC dependencies "
            "because it avoids cold starts and supports least-privilege private subnets "
            "[WAF-SEC-01] [SLS-CMP-01]."
        )
    cited_ids = re.findall(r"\[([^]]+)\]", why)
    for citation in cited_ids:
        if citation not in retrieved_ids:
            why = why.replace(f" [{citation}]", "")
    return ComputeComparison(
        recommended_service=best.service,
        why_better=why,
        policy_citations=[citation for citation in cited_ids if citation in retrieved_ids],
        options=options,
    )


def _slug(name: str, used: set[str]) -> str:
    base = re.sub(r"[^a-z0-9-]+", "-", name.lower()).strip("-")[:40] or "app"
    if not base[0].isalpha():
        base = f"svc-{base}"[:40]
    candidate = base
    idx = 2
    while candidate in used:
        suffix = f"-{idx}"
        candidate = f"{base[: 40 - len(suffix)]}{suffix}"
        idx += 1
    used.add(candidate)
    return candidate


def price_component(
    comp: Component,
    prices: PriceTable | None = None,
    *,
    fallback_source: Literal["fallback", "fallback_baseline"] = "fallback",
) -> CostLine:
    """Compute a deterministic monthly USD CostLine, flagging price_table vs fallback."""
    if prices is not None:
        from cloudpilot_ai.architecture.pricing import monthly

        items = prices.items
        if (
            comp.type == ComponentType.ECS_SERVICE
            and "fargate_vcpu_hour" in items
            and "fargate_gb_hour" in items
        ):
            vcpu = float(str(comp.config.get("cpu") or 256)) / 1024.0
            mem_gb = float(str(comp.config.get("memory") or 512)) / 1024.0
            count = float(str(comp.config.get("desired_count") or 1))
            usd = round(
                count
                * (
                    monthly(prices["fargate_vcpu_hour"], vcpu, hourly=True)
                    + monthly(prices["fargate_gb_hour"], mem_gb, hourly=True)
                ),
                2,
            )
            return CostLine(
                component_id=comp.id,
                monthly_usd=usd,
                basis=f"{counted(int(count), 'copy', 'copies')} on Fargate "
                f"({vcpu} vCPU, {mem_gb} GB) x 730h",
                pricing_source="price_table",
            )
        if comp.type == ComponentType.ALB and "alb_hour" in items and "alb_lcu_hour" in items:
            usd = round(
                monthly(prices["alb_hour"], 1, hourly=True)
                + monthly(prices["alb_lcu_hour"], 0.5, hourly=True),
                2,
            )
            return CostLine(
                component_id=comp.id,
                monthly_usd=usd,
                basis="1 ALB base hourly charge + 0.5 LCU baseline",
                pricing_source="price_table",
            )
        if comp.type == ComponentType.RDS:
            engine = str(comp.config.get("engine") or "postgres").lower()
            storage_gb = float(str(comp.config.get("storage_gb") or 20))
            multi_az = bool(comp.config.get("multi_az"))
            read_replica = bool(comp.config.get("read_replica"))
            inst_mult = (2.0 if multi_az else 1.0) + (1.0 if read_replica else 0.0)
            if "aurora" in engine and "aurora_serverless_v2_acu_hour" in items:
                acus = float(str(comp.config.get("min_acu") or 0.5))
                usd = round(
                    monthly(prices["aurora_serverless_v2_acu_hour"], acus * inst_mult, hourly=True)
                    + monthly(prices["rds_gp3_gb_month"], storage_gb, hourly=False),
                    2,
                )
                return CostLine(
                    component_id=comp.id,
                    monthly_usd=usd,
                    basis=(
                        f"Aurora Serverless v2 ({acus} ACU x {int(inst_mult)}x, "
                        f"{int(storage_gb)} GB)"
                    ),
                    pricing_source="price_table",
                )
            if "rds_postgres_t4g_micro_hour" in items and "rds_gp3_gb_month" in items:
                inst_class = str(comp.config.get("instance_class") or "db.t4g.micro")
                class_mult = (
                    2.0 if "medium" in inst_class else (4.0 if "large" in inst_class else 1.0)
                )
                usd = round(
                    monthly(
                        prices["rds_postgres_t4g_micro_hour"],
                        inst_mult * class_mult,
                        hourly=True,
                    )
                    + monthly(prices["rds_gp3_gb_month"], storage_gb, hourly=False),
                    2,
                )
                return CostLine(
                    component_id=comp.id,
                    monthly_usd=usd,
                    basis=(
                        f"{engine} ({inst_class}, multi_az={multi_az}, "
                        f"replica={read_replica}, {int(storage_gb)} GB)"
                    ),
                    pricing_source="price_table",
                )
        if comp.type == ComponentType.ELASTICACHE and "elasticache_redis_t4g_micro_hour" in items:
            usd = monthly(prices["elasticache_redis_t4g_micro_hour"], 1, hourly=True)
            return CostLine(
                component_id=comp.id,
                monthly_usd=usd,
                basis="1 cache.t4g.micro Redis node x 730h",
                pricing_source="price_table",
            )
        if comp.type == ComponentType.LAMBDA and "lambda_gb_second" in items:
            reqs = float(
                str(
                    comp.config.get("monthly_requests")
                    or float(str(comp.config.get("monthly_millions") or 1.0)) * 1_000_000
                )
            )
            gb_sec = float(
                str(
                    comp.config.get("monthly_gb_seconds")
                    or max(
                        100_000.0,
                        reqs * 0.1 * (float(str(comp.config.get("memory_mb") or 512)) / 1024),
                    )
                )
            )
            req_usd = (
                monthly(prices["lambda_request"], reqs, hourly=False)
                if "lambda_request" in items
                else 0.0
            )
            usd = round(req_usd + monthly(prices["lambda_gb_second"], gb_sec, hourly=False), 2)
            return CostLine(
                component_id=comp.id,
                monthly_usd=usd,
                basis=f"Lambda ({int(reqs):,} requests + {int(gb_sec):,} GB-s/mo)",
                pricing_source="price_table",
            )
        if comp.type == ComponentType.S3 and "s3_standard_gb_month" in items:
            gb = float(str(comp.config.get("storage_gb") or 20))
            usd = monthly(prices["s3_standard_gb_month"], gb, hourly=False)
            return CostLine(
                component_id=comp.id,
                monthly_usd=usd,
                basis=f"{int(gb)} GB S3 Standard storage",
                pricing_source="price_table",
            )
        if comp.type == ComponentType.CLOUDFRONT and "cloudfront_us_transfer_out_gb" in items:
            gb = float(str(comp.config.get("egress_gb") or 10))
            usd = monthly(prices["cloudfront_us_transfer_out_gb"], gb, hourly=False)
            return CostLine(
                component_id=comp.id,
                monthly_usd=usd,
                basis=f"{int(gb)} GB CloudFront US data transfer out",
                pricing_source="price_table",
            )
        if comp.type == ComponentType.ECR and "ecr_storage_gb_month" in items:
            gb = float(str(comp.config.get("storage_gb") or 10))
            usd = monthly(prices["ecr_storage_gb_month"], gb, hourly=False)
            return CostLine(
                component_id=comp.id,
                monthly_usd=usd,
                basis=f"{int(gb)} GB ECR container image storage",
                pricing_source="price_table",
            )
        if comp.type == ComponentType.SECRETS_MANAGER and "secretsmanager_secret_month" in items:
            usd = monthly(prices["secretsmanager_secret_month"], 1, hourly=False)
            return CostLine(
                component_id=comp.id,
                monthly_usd=usd,
                basis="1 AWS Secrets Manager secret",
                pricing_source="price_table",
            )
        if comp.type == ComponentType.ROUTE53 and "route53_hosted_zone_month" in items:
            usd = monthly(prices["route53_hosted_zone_month"], 1, hourly=False)
            return CostLine(
                component_id=comp.id,
                monthly_usd=usd,
                basis="1 Route 53 hosted zone",
                pricing_source="price_table",
            )
        if (
            comp.type == ComponentType.CLOUDWATCH
            and "cloudwatch_logs_ingest_gb" in items
            and "cloudwatch_logs_storage_gb_month" in items
        ):
            usd = round(
                monthly(prices["cloudwatch_logs_ingest_gb"], 1.0, hourly=False)
                + monthly(prices["cloudwatch_logs_storage_gb_month"], 1.0, hourly=False),
                2,
            )
            return CostLine(
                component_id=comp.id,
                monthly_usd=usd,
                basis="1 GB CloudWatch log ingestion + storage",
                pricing_source="price_table",
            )
        if comp.type == ComponentType.SQS and "sqs_standard_million_requests" in items:
            usd = monthly(prices["sqs_standard_million_requests"], 1.0, hourly=False)
            return CostLine(
                component_id=comp.id,
                monthly_usd=usd,
                basis="1M SQS Standard queue requests/mo",
                pricing_source="price_table",
            )
        if (
            comp.type == ComponentType.OTHER
            and comp.config.get("kind") == "apigateway_http"
            and "apigateway_http_million_requests" in items
        ):
            usd = monthly(prices["apigateway_http_million_requests"], 1.0, hourly=False)
            return CostLine(
                component_id=comp.id,
                monthly_usd=usd,
                basis="1M API Gateway HTTP API requests/mo",
                pricing_source="price_table",
            )
        if (
            comp.type == ComponentType.OTHER
            and comp.config.get("kind") == "dynamodb"
            and "dynamodb_storage_gb_month" in items
        ):
            gb = float(str(comp.config.get("storage_gb") or 5))
            wru_usd = (
                monthly(prices["dynamodb_write_request_unit"], 1_000_000, hourly=False)
                if "dynamodb_write_request_unit" in items
                else 0.0
            )
            usd = round(wru_usd + monthly(prices["dynamodb_storage_gb_month"], gb, hourly=False), 2)
            return CostLine(
                component_id=comp.id,
                monthly_usd=usd,
                basis=f"DynamoDB on-demand (1M WRU + {int(gb)} GB storage)",
                pricing_source="price_table",
            )

    base_usd, basis = _FALLBACK_UNIT_PRICES.get(
        comp.type, (0.0, "Unpriced custom AWS resource (fallback)")
    )
    return CostLine(
        component_id=comp.id,
        monthly_usd=base_usd,
        basis=basis,
        pricing_source=fallback_source,
    )


def recompute_cost(
    components: list[Component],
    *,
    pricing_as_of: str,
    region: str = "us-east-1",
    confidence: float = 0.75,
    workload_profile: WorkloadProfile | None = None,
    archetype: str | None = None,
) -> CostEstimate:
    """Recompute CostEstimate from components so monthly_total always equals sum(lines)."""
    from cloudpilot_ai.architecture import web_app
    from cloudpilot_ai.architecture.pricing import load_price_table

    try:
        prices = load_price_table(region)
        as_of = prices.pricing_as_of
    except LookupError:
        prices = None
        as_of = pricing_as_of

    fb_source: Literal["fallback", "fallback_baseline"] = (
        "fallback_baseline" if workload_profile is None else "fallback"
    )
    lines: list[CostLine] = []
    if archetype == WEB_APP and prices is not None:  # as its stack builds it
        ours = [
            c
            for c in components
            if c.type in WEB_APP_PARTS
            and (c.type is not ComponentType.RDS or c.config.get("engine") in ENGINE_VERSIONS)
        ]
        lines = web_app.cost_lines(ours, prices)
        components = [c for c in components if c not in ours]
    lines += [price_component(c, prices, fallback_source=fb_source) for c in components]
    total = round(sum(line.monthly_usd for line in lines), 2)
    return CostEstimate(
        currency="USD",
        monthly_total=total,
        lines=lines,
        pricing_as_of=as_of,
        confidence=confidence,
    )


def _build_architecture(
    report: AnalysisReport,
    *,
    source_analysis_id: UUID,
    region: str = "us-east-1",
    workload_profile: WorkloadProfile | None = None,
    llm: LLMGateway | None = None,
    grounded: bool = False,
) -> ArchitecturePlan:
    """Phase 2: Convert AnalysisReport (+ optional WorkloadProfile) into an ArchitecturePlan.

    When workload_profile is provided, drives serverless vs. container sizing, auto-scaling
    min/max capacity, Multi-AZ HA, storage growth, and regional price-table selection.
    When omitted, falls back to baseline sizing and marks fallback lines as fallback_baseline.
    """
    eff_region = workload_profile.region if workload_profile is not None else region
    prices: PriceTable | None = None
    region_fallback = False
    if not grounded:
        from cloudpilot_ai.architecture.pricing import PriceTableMissing, load_price_table

        try:
            prices = load_price_table(eff_region)
        except PriceTableMissing:
            region_fallback = True

    if not grounded and workload_profile is None and prices is not None:
        from cloudpilot_ai.architecture import web_app

        fit = web_app.eligibility(report)
        if fit.ok:
            plan = web_app.design(report, fit, source_analysis_id=source_analysis_id, prices=prices)
            baseline_lines = [
                line.model_copy(update={"pricing_source": "fallback_baseline"})
                for line in plan.cost.lines
            ]
            return plan.model_copy(
                update={"cost": plan.cost.model_copy(update={"lines": baseline_lines})}
            )

    method = report.recommendation.method if report.recommendation else "container"
    if workload_profile is not None and method != "static_site":
        method = "serverless" if workload_profile.expected_users < 1000 else "container"
    used_ids: set[str] = set()
    components: list[Component] = []

    if method == "static_site":
        s3_id = _slug("site-bucket", used_ids)
        cf_id = _slug("cdn", used_ids)
        components.extend(
            [
                Component(
                    id=s3_id,
                    type=ComponentType.S3,
                    config={"versioning": True, "public_access_block": True},
                    rationale="Private Amazon S3 bucket hosting compiled static assets.",
                ),
                Component(
                    id=cf_id,
                    type=ComponentType.CLOUDFRONT,
                    depends_on=[s3_id],
                    config={"origin_access_control": True, "https_only": True},
                    rationale="Amazon CloudFront CDN with Origin Access Control for HTTPS.",
                ),
            ]
        )
        public_endpoints = [f"{cf_id}:HTTPS"]
    else:
        vpc_id = _slug("vpc", used_ids)
        secrets_id = _slug("secrets", used_ids)
        logs_id = _slug("logs", used_ids)
        components.extend(
            [
                Component(
                    id=vpc_id,
                    type=ComponentType.VPC,
                    config={"cidr": "10.42.0.0/16", "availability_zones": 2},
                    rationale="Isolated 2-AZ VPC with public and private subnets.",
                ),
                Component(
                    id=secrets_id,
                    type=ComponentType.SECRETS_MANAGER,
                    depends_on=[vpc_id],
                    config={"kms_key": "aws/secretsmanager"},
                    rationale="AWS Secrets Manager for runtime injection of non-hardcoded secrets.",
                ),
                Component(
                    id=logs_id,
                    type=ComponentType.CLOUDWATCH,
                    config={"retention_days": 14},
                    rationale="Centralized CloudWatch log group for application stdout/stderr.",
                ),
            ]
        )

        # Data stores & queues from AnalysisReport (plus workload-driven sizing/HA)
        wp_users = workload_profile.expected_users if workload_profile else 1000
        wp_ratio = workload_profile.peak_to_avg_ratio if workload_profile else 1.0
        wp_multi_az = bool(workload_profile and workload_profile.availability_target >= 99.95)
        wp_storage_gb = (
            max(20, int(20 + workload_profile.monthly_data_growth_gb * 12))
            if workload_profile
            else 20
        )
        wp_read_replica = wp_users > 50_000
        wp_db_class = "db.t4g.medium" if wp_users > 50_000 else "db.t4g.micro"

        db_deps: list[str] = []
        has_cache = any(d.engine in {"redis", "memcached"} for d in report.data_stores)
        for ds in report.data_stores:
            if ds.engine in {"postgresql", "mysql", "mariadb"}:
                if method == "serverless":
                    ddb_id = _slug("dynamodb", used_ids)
                    components.append(
                        Component(
                            id=ddb_id,
                            type=ComponentType.OTHER,
                            depends_on=[vpc_id],
                            config={"kind": "dynamodb"},
                            rationale="Serverless-first DynamoDB table for <1K user workload.",
                        )
                    )
                    db_deps.append(ddb_id)
                else:
                    ds_id = _slug(f"db-{ds.engine}", used_ids)
                    components.append(
                        Component(
                            id=ds_id,
                            type=ComponentType.RDS,
                            depends_on=[vpc_id],
                            config={
                                "engine": ds.engine,
                                "instance_class": wp_db_class,
                                "storage_gb": wp_storage_gb,
                                "multi_az": wp_multi_az or wp_users > 50_000,
                                "read_replica": wp_read_replica,
                            },
                            rationale=f"Managed Amazon RDS ({ds.engine}) in private subnets.",
                        )
                    )
                    db_deps.append(ds_id)
            elif ds.engine in {"redis", "memcached"}:
                cache_id = _slug(f"cache-{ds.engine}", used_ids)
                components.append(
                    Component(
                        id=cache_id,
                        type=ComponentType.ELASTICACHE,
                        depends_on=[vpc_id],
                        config={"engine": ds.engine, "node_type": "cache.t4g.micro"},
                        rationale=f"Managed ElastiCache ({ds.engine}) for low-latency caching.",
                    )
                )
                db_deps.append(cache_id)
            elif ds.engine in {"sqs", "rabbitmq", "kafka"}:
                q_id = _slug("queue", used_ids)
                components.append(
                    Component(
                        id=q_id,
                        type=ComponentType.SQS,
                        config={"visibility_timeout_sec": 30},
                        rationale=f"Managed Amazon SQS queue replacing/backing {ds.engine}.",
                    )
                )
                db_deps.append(q_id)
            elif ds.engine == "dynamodb":
                ddb_id = _slug("dynamodb", used_ids)
                components.append(
                    Component(
                        id=ddb_id,
                        type=ComponentType.OTHER,
                        depends_on=[vpc_id],
                        config={"kind": "dynamodb"},
                        rationale="Managed Amazon DynamoDB table with on-demand billing.",
                    )
                )
                db_deps.append(ddb_id)

        if wp_users > 50_000 and not has_cache and method == "container":
            cache_id = _slug("cache-redis", used_ids)
            components.append(
                Component(
                    id=cache_id,
                    type=ComponentType.ELASTICACHE,
                    depends_on=[vpc_id],
                    config={"engine": "redis", "node_type": "cache.t4g.micro"},
                    rationale="Added ElastiCache Redis to offload >50K user read traffic.",
                )
            )
            db_deps.append(cache_id)

        services: list[DetectedService] = list(report.services) or [
            DetectedService(
                name="app",
                service_type=ServiceType.API,
                confidence=0.6,
                port=8000,
                has_dockerfile=True,
            )
        ]

        http_services = [
            s for s in services if s.service_type in {ServiceType.API, ServiceType.WEB}
        ]
        alb_id: str | None = None
        if http_services and method != "serverless":
            alb_id = _slug("alb", used_ids)
            components.append(
                Component(
                    id=alb_id,
                    type=ComponentType.ALB,
                    depends_on=[vpc_id],
                    config={
                        "scheme": "internet-facing",
                        "listener": "HTTP:80",
                        "health_check_path": http_services[0].health_endpoint or "/",
                    },
                    rationale="Application Load Balancer terminating public HTTP traffic.",
                )
            )
        public_endpoints = [f"{alb_id}:80"] if alb_id else []

        for svc in services:
            svc_id = _slug(svc.name, used_ids)
            if method == "serverless":
                monthly_reqs = (
                    workload_profile.expected_users
                    * workload_profile.avg_requests_per_user_per_day
                    * 30
                    if workload_profile
                    else 1_000_000
                )
                components.append(
                    Component(
                        id=svc_id,
                        type=ComponentType.LAMBDA,
                        serves_service=svc.name,
                        depends_on=[vpc_id, secrets_id, logs_id, *db_deps],
                        config={
                            "runtime": svc.language or "python3.12",
                            "memory_mb": 512,
                            "monthly_requests": monthly_reqs,
                        },
                        rationale=f"AWS Lambda function running serverless handler for {svc.name}.",
                    )
                )
            else:
                ecr_id = _slug(f"ecr-{svc.name}", used_ids)
                components.append(
                    Component(
                        id=ecr_id,
                        type=ComponentType.ECR,
                        config={"scan_on_push": True},
                        rationale=f"Private ECR container registry for {svc.name}.",
                    )
                )
                deps = [vpc_id, ecr_id, secrets_id, logs_id, *db_deps]
                if svc in http_services and alb_id is not None:
                    deps.append(alb_id)
                min_cap = max(1, math.ceil(wp_users / 10_000)) if workload_profile else 1
                max_cap = max(min_cap, math.ceil(min_cap * wp_ratio)) if workload_profile else 1
                cpu_val, mem_val, ecs_rationale = _calculate_fargate_sizing(
                    svc,
                    report,
                    workload_profile,
                    max_capacity=max_cap,
                )
                components.append(
                    Component(
                        id=svc_id,
                        type=ComponentType.ECS_SERVICE,
                        serves_service=svc.name,
                        depends_on=deps,
                        config={
                            "port": svc.port or 8000,
                            "cpu": cpu_val,
                            "memory": mem_val,
                            "desired_count": min_cap,
                            "min_capacity": min_cap,
                            "max_capacity": max_cap,
                            **({"monthly_task_hours": 730.0} if grounded else {}),
                        },
                        rationale=ecs_rationale,
                    )
                )

    assumptions = [
        Assumption(
            statement=(
                f"Workload-driven sizing for {workload_profile.expected_users:,} users "
                f"({workload_profile.peak_to_avg_ratio}x peak ratio, "
                f"{workload_profile.availability_target}% SLA)."
                if workload_profile
                else "No WorkloadProfile provided; baseline 1-task sizing used (fallback_baseline)."
            ),
            impact=Impact.MEDIUM,
        )
    ]
    if region_fallback:
        assumptions.append(
            Assumption(
                statement=(
                    f"No AWS price table found for region '{eff_region}'; "
                    "cost lines marked pricing_source='fallback' use baseline estimates."
                ),
                impact=Impact.HIGH,
            )
        )

    legacy_policies = (
        []
        if grounded
        else retrieve_policies(components, workload_profile=workload_profile, top_k=3)
    )
    for policy in legacy_policies:
        assumptions.append(
            Assumption(
                statement=f"[{policy.policy_id}] {policy.title}: {policy.guidance}",
                impact=Impact.LOW,
            )
        )

    confidence = min(0.85, max(0.5, report.overall_confidence))
    if grounded:
        cost = CostEstimate(monthly_total=0, pricing_as_of="unknown", confidence=confidence)
    else:
        cost = recompute_cost(
            components,
            pricing_as_of=prices.pricing_as_of if prices else "2026-09-11",
            region=eff_region,
            confidence=confidence,
            workload_profile=workload_profile,
        )

    risks = list(report.warnings)
    if region_fallback:
        risks.insert(
            0,
            Finding(
                code="NOT_AUTOMATED",
                severity=Severity.WARNING,
                message=(
                    f"No AWS price table for region '{eff_region}'; deployment is not automated."
                ),
            ),
        )

    return ArchitecturePlan(
        schema_version="1.1",
        source_analysis_id=source_analysis_id,
        archetype=None,
        automated=not region_fallback,
        region=eff_region,
        workload_profile=workload_profile,
        components=components,
        assumptions=assumptions,
        security=SecurityDesign(
            network_isolation=(
                "Public ingress restricted to ALB/CloudFront; data tier in private subnets."
            ),
            encryption_at_rest=True,
            encryption_in_transit=True,
            secrets_strategy="AWS Secrets Manager injected via IAM task execution role.",
            public_endpoints=public_endpoints,
        ),
        cost=cost,
        risks=risks,
        requires_human_approval=True,
    )


# A child of the backend's "cloudpilot" logger, so these lines reach its handlers.
_REFINE_LOG = logging.getLogger("cloudpilot.ai.architect")
_HEALTH_PATH = re.compile(r"(?<![\w])/health[\w/-]*")
_TLS_WORDS = re.compile(r"\b(https|tls|ssl|acm|certificate)\b", re.IGNORECASE)
_NAT_WORDS = re.compile(r"\bnat\b", re.IGNORECASE)


def _plan_facts(plan: ArchitecturePlan) -> str:
    """The plan as the model must take it: components with their config, and the known risks."""
    lines = [f"Region: {plan.region}"]
    for c in plan.components:
        config = ", ".join(
            f"{k}={v}" for k, v in sorted(c.config.items()) if not isinstance(v, dict)
        )
        lines.append(f"- {c.id} ({c.type.value}): {config}"[:400])
    for r in plan.risks:
        lines.append(f"Risk {r.code}: {r.message}"[:300])
    return "\n".join(lines)


def _contradicts_plan(statement: str, plan: ArchitecturePlan) -> str | None:
    """Reject assumptions that contradict facts of the deterministic plan (seen live)."""
    http_only = any(r.code == "HTTP_ONLY" for r in plan.risks)
    if http_only and _TLS_WORDS.search(statement):
        return "claims TLS/HTTPS on an HTTP-only plan"
    has_nat = any("nat" in str(v).lower() for c in plan.components for v in c.config.values())
    if not has_nat and _NAT_WORDS.search(statement) and "no nat" not in statement.lower():
        return "claims a NAT gateway the plan does not have"
    health_paths = {
        str(c.config["health_path"]) for c in plan.components if c.config.get("health_path")
    }
    if health_paths:
        mentioned = set(_HEALTH_PATH.findall(statement))
        if mentioned - health_paths:
            return "names a health path the plan does not use"
    return None


def _refine_with_llm(
    plan: ArchitecturePlan, report: AnalysisReport, llm: LLMGateway | None
) -> ArchitecturePlan:
    """Optional model step for every non-grounded plan: up to three extra assumptions.

    The model sees the full plan (components, config, risks) and may only add what the plan
    leaves open. Components, sizes and costs stay deterministic; statements that contradict the
    plan are dropped; any failure keeps the plan as it is and is logged, never raised.
    """
    if llm is None or not llm.available:
        return plan
    try:
        resp = llm.complete_json(
            task="architecture_refinement",
            system=(
                "You are an AWS Solutions Architect reviewing a FIXED architecture plan. "
                "Do not change it and never contradict it: no components, networking, TLS, "
                "ports or paths that the plan does not state. Add at most three short "
                "assumptions about the application or its operation that the plan leaves "
                "open. Never include secrets. Return ArchitectureRefinement JSON."
            ),
            user=(
                f"Repository summary: {report.summary}\n"
                f"The plan (authoritative):\n{_plan_facts(plan)}\n"
                "Existing assumptions (do not repeat):\n"
                + "\n".join(f"- {a.statement[:200]}" for a in plan.assumptions[:12])
            ),
            schema=ArchitectureRefinement,
        )
    except Exception as exc:
        _REFINE_LOG.warning("llm_architecture_refinement_skipped: %s", exc)
        return plan
    if not isinstance(resp.data, ArchitectureRefinement):
        return plan
    added: list[Assumption] = []
    dropped: list[str] = []
    existing = {a.statement.strip().lower() for a in plan.assumptions}
    for stmt in resp.data.additional_assumptions[:3]:
        text = stmt.strip()[:450]
        if not text or text.lower() in existing:
            continue
        reason = _contradicts_plan(text, plan)
        if reason:
            dropped.append(reason)
            continue
        added.append(Assumption(statement=text, impact=Impact.LOW))
    usage = resp.usage
    _REFINE_LOG.info(
        "llm_architecture_refinement provider=%s model=%s in=%s out=%s added=%s dropped=%s",
        getattr(usage, "provider", None),
        getattr(usage, "model", None),
        getattr(usage, "input_tokens", None),
        getattr(usage, "output_tokens", None),
        len(added),
        dropped,
    )
    if not added:
        return plan
    return plan.model_copy(update={"assumptions": [*plan.assumptions, *added]})


def propose_architecture(
    report: AnalysisReport,
    *,
    source_analysis_id: UUID,
    region: str = "us-east-1",
    workload_profile: WorkloadProfile | None = None,
    llm: LLMGateway | None = None,
) -> ArchitecturePlan:
    """What the product proposes: the design CloudPilot deploys itself whenever the report fits it
    and the region has prices. Anything else gets a recommendation to discuss."""
    from cloudpilot_ai.architecture import web_app
    from cloudpilot_ai.architecture.pricing import PriceTableMissing, load_price_table

    chosen = workload_profile.region if workload_profile is not None else region
    fit = web_app.eligibility(report)
    if fit.ok and fit.service is not None:
        try:
            prices = load_price_table(chosen)
        except PriceTableMissing:
            pass
        else:
            plan = web_app.design(report, fit, source_analysis_id=source_analysis_id, prices=prices)
            if workload_profile is not None:
                language = (fit.service.language or "").strip().lower()
                *_, per_vcpu = _RUNTIME_BASELINES.get(language, (256, 512, 150.0))
                plan = web_app.with_workload(plan, workload_profile, per_vcpu)
            return _refine_with_llm(plan, report, llm)
    return recommend_architecture(
        report,
        source_analysis_id=source_analysis_id,
        region=region,
        workload_profile=workload_profile,
        llm=llm,
    )


def recommend_architecture(
    report: AnalysisReport,
    *,
    source_analysis_id: UUID,
    region: str = "us-east-1",
    workload_profile: WorkloadProfile | None = None,
    llm: LLMGateway | None = None,
    policy_store: ChromaPolicyVectorStore | None = None,
    rate_catalog: dict[str, PriceRateEvidence] | None = None,
    require_grounding: bool = False,
    arm64_compatible_services: frozenset[str] = frozenset(),
    policy_version: str | None = None,
    policy_applicability: frozenset[str] = frozenset(),
) -> ArchitecturePlan:
    """Build the plan and use verified evidence when B5 grounding is enabled."""
    grounded = (
        require_grounding
        or policy_store is not None
        or rate_catalog is not None
        or bool(arm64_compatible_services)
    )
    plan = _build_architecture(
        report,
        source_analysis_id=source_analysis_id,
        region=region,
        workload_profile=workload_profile,
        llm=llm,
        grounded=grounded,
    )
    if not grounded:
        return _refine_with_llm(plan, report, llm)
    docs = retrieve_policies_hybrid(
        plan.components,
        workload_profile=workload_profile,
        mode="hybrid",
        store=policy_store,
        top_k=12,
        version=policy_version,
        applicability=policy_applicability,
    )
    # Cost verification needs evidence from the exact service, even on mixed-service plans.
    by_id = {doc.policy_id: doc for doc in docs}
    if policy_store is not None:
        for service in sorted({component.type.value for component in plan.components}):
            for doc in retrieve_policies_hybrid(
                plan.components,
                workload_profile=workload_profile,
                query=service,
                mode="hybrid",
                store=policy_store,
                service=service,
                top_k=4,
                version=policy_version,
                applicability=policy_applicability,
            ):
                by_id[doc.policy_id] = doc
    docs = list(by_id.values())
    if arm64_compatible_services:
        arm_docs = [
            doc
            for doc in docs
            if doc.provenance
            and doc.provenance.cloudpilot_policy_id
            and doc.provenance.cloudpilot_policy_id.startswith("CP.ARM64.")
        ]
        if arm_docs:
            components = [
                comp.model_copy(
                    update={
                        "config": {**comp.config, "cpu_architecture": "ARM64"},
                    }
                )
                if comp.type == ComponentType.ECS_SERVICE and comp.id in arm64_compatible_services
                else comp
                for comp in plan.components
            ]
            plan = plan.model_copy(update={"components": components})
    catalog = rate_catalog or {}
    lines = [
        ground_cost_line(comp, region=plan.region, retrieved_docs=docs, rate_catalog=catalog)
        for comp in plan.components
    ]
    partial = any(line.grounding and line.grounding.status == "unknown" for line in lines)
    timestamps = [
        rate.pricing_as_of
        for line in lines
        if line.grounding
        for rate in line.grounding.rates
        if line.grounding.status == "verified"
    ]
    assumptions = [
        *plan.assumptions,
        *[
            Assumption(statement=f"[{doc.policy_id}] {doc.title}"[:500], impact=Impact.LOW)
            for doc in docs
        ],
    ]
    if partial:
        assumptions.append(
            Assumption(
                statement="Monthly total is a verified subtotal. Unknown cost lines are excluded.",
                impact=Impact.HIGH,
            )
        )
    plan = plan.model_copy(
        update={
            "assumptions": assumptions,
            "cost": CostEstimate(
                monthly_total=round(sum(line.monthly_usd for line in lines), 2),
                lines=lines,
                pricing_as_of=min(timestamps, default="unknown"),
                confidence=0.5 if partial else plan.cost.confidence,
                total_is_partial=partial,
            ),
        }
    )
    receipt = verify_architecture_guardrails(
        plan,
        retrieved_policy_ids={cid for doc in docs for cid in citation_ids(doc)},
        retrieved_docs=docs,
        rate_catalog=catalog,
        require_grounded_cost=True,
    )
    if not receipt.passed:
        raise ValueError("Architecture failed deterministic grounding verification")
    return plan
