"""Phase 2: General AWS Architecture Recommender built on existing contracts & price tables."""

from __future__ import annotations

import logging
import math
import re
from typing import TYPE_CHECKING, Literal
from uuid import UUID

from pydantic import Field

from cloudpilot_ai.architecture.grounded_cost import ground_cost_line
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
    CacheLayerSpec,
    CachingDesign,
    Component,
    ComponentType,
    CostEstimate,
    CostLine,
    DeploymentManagerDesign,
    DeploymentSafetyDesign,
    DetectedService,
    Finding,
    HealthCheckSpec,
    Impact,
    IngressRoute,
    MemorySizingSpec,
    NginxProxySpec,
    NginxUpstream,
    PriceRateEvidence,
    ReleaseVersioningSpec,
    RollbackSpec,
    RolloutAlarmSpec,
    RolloutStrategy,
    ScalingSpec,
    SecurityDesign,
    ServiceLink,
    ServiceType,
    Severity,
    StorageMemoryDesign,
    StorageVolumeSpec,
    Strict,
    TopologyDesign,
    TopologyPattern,
    WorkloadProfile,
)
from cloudpilot_ai.verification.architecture_guardrails import verify_architecture_guardrails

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
_UPLOAD_STORAGE_SIGNALS = frozenset(
    {
        "multer",
        "formidable",
        "busboy",
        "sharp",
        "pillow",
        "pil",
        "boto3",
        "minio",
        "cloudinary",
        "active_storage",
        "carrierwave",
        "django-storages",
    }
)
_SHARED_FS_SIGNALS = frozenset({"wordpress", "drupal", "magento", "nfs", "efs", "shared-storage"})
_EC2_MEMORY_MIB: dict[str, int] = {
    "t4g.micro": 1024,
    "t4g.small": 2048,
    "t4g.medium": 4096,
    "t4g.large": 8192,
}


def _stack_tokens(report: AnalysisReport) -> set[str]:
    return {
        *(f.name.lower() for f in report.frameworks),
        *(d.name.lower() for d in report.dependencies),
        *(ds.engine.lower() for ds in report.data_stores),
    }


def _select_ec2_sizing(
    services: list[DetectedService],
    report: AnalysisReport,
) -> tuple[str, int, int]:
    """Choose EC2 instance_type, RAM (MiB), and gp3 root EBS size (GB) from stack signals."""
    tokens = _stack_tokens(report)
    langs = {(s.language or "").strip().lower() for s in services} | {
        lang.name.strip().lower() for lang in report.languages
    }
    has_ml = any(sig in tok for sig in _ML_STACK_SIGNALS for tok in tokens)
    has_jvm_or_heavy = bool(langs & {"java", "kotlin", "scala", "csharp", "dotnet"}) or any(
        sig in tok for sig in _HEAVY_STACK_SIGNALS for tok in tokens
    )
    if has_ml:
        return "t4g.large", 8192, 50
    if has_jvm_or_heavy:
        return "t4g.medium", 4096, 30
    if len(services) > 1:
        return "t4g.small", 2048, 30
    return "t4g.micro", 1024, 20


def _select_lambda_memory_mb(svc: DetectedService, report: AnalysisReport) -> int:
    tokens = _stack_tokens(report)
    lang = (svc.language or "").strip().lower()
    if any(sig in tok for sig in _ML_STACK_SIGNALS for tok in tokens):
        return 2048
    if lang in {"java", "kotlin", "scala", "csharp", "dotnet"} or any(
        sig in tok for sig in _HEAVY_STACK_SIGNALS for tok in tokens
    ):
        return 1024
    return 512


def _select_fargate_ephemeral_gb(report: AnalysisReport) -> int:
    tokens = _stack_tokens(report)
    if any(sig in tok for sig in _ML_STACK_SIGNALS for tok in tokens):
        return 50
    if any(sig in tok for sig in _HEAVY_STACK_SIGNALS for tok in tokens):
        return 30
    return 21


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
    ComponentType.EC2: (7.59, "1 t4g.micro EC2 host x 730h (fallback)"),
    ComponentType.EFS: (6.0, "20 GB Amazon EFS Standard storage x $0.30/GB-month (fallback)"),
    ComponentType.NGINX: (0.0, "Open-source Nginx reverse proxy co-hosted on server ($0 license)"),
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
                basis=f"{int(count)} Fargate task(s) ({vcpu} vCPU, {mem_gb} GB) x 730h",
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
            engine = str(comp.config.get("engine") or "redis").lower()
            node_type = str(comp.config.get("node_type") or "cache.t4g.micro")
            multi_az = bool(comp.config.get("multi_az"))
            num_nodes = max(
                1, int(str(comp.config.get("num_cache_nodes") or (2 if multi_az else 1)))
            )
            class_mult = (
                8.0
                if "large" in node_type
                else (4.0 if "medium" in node_type else (2.0 if "small" in node_type else 1.0))
            )
            usd = monthly(
                prices["elasticache_redis_t4g_micro_hour"],
                num_nodes * class_mult,
                hourly=True,
            )
            return CostLine(
                component_id=comp.id,
                monthly_usd=usd,
                basis=f"{num_nodes} {node_type} {engine} node(s) (multi_az={multi_az}) x 730h",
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

    if comp.type == ComponentType.EFS:
        gb = float(str(comp.config.get("storage_gb") or 20))
        usd = round(gb * 0.30, 2)
        return CostLine(
            component_id=comp.id,
            monthly_usd=usd,
            basis=f"{int(gb)} GB Amazon EFS Standard storage (fallback)",
            pricing_source=fallback_source,
        )

    if comp.type == ComponentType.EC2:
        itype = str(comp.config.get("instance_type") or "t4g.micro")
        mult = (
            8.0
            if "large" in itype
            else (4.0 if "medium" in itype else (2.0 if "small" in itype else 1.0))
        )
        root_gb_raw = comp.config.get("root_volume_size_gb")
        ebs_usd = float(str(root_gb_raw)) * 0.08 if root_gb_raw is not None else 0.0
        usd = round(7.59 * mult + ebs_usd, 2)
        ebs_note = (
            f" + {int(float(str(root_gb_raw)))} GB gp3 EBS" if root_gb_raw is not None else ""
        )
        return CostLine(
            component_id=comp.id,
            monthly_usd=usd,
            basis=f"1 {itype} EC2 host x 730h{ebs_note} (fallback)",
            pricing_source=fallback_source,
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
) -> CostEstimate:
    """Recompute CostEstimate from components so monthly_total always equals sum(lines)."""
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
    lines = [price_component(c, prices, fallback_source=fb_source) for c in components]
    total = round(sum(line.monthly_usd for line in lines), 2)
    return CostEstimate(
        currency="USD",
        monthly_total=total,
        lines=lines,
        pricing_as_of=as_of,
        confidence=confidence,
    )


def _service_route_path(
    svc: DetectedService, svc_id: str, idx: int, total_http: int
) -> tuple[str, Literal["path", "default"]]:
    """Assign deterministic ALB/Nginx routing rules for single- vs multi-service repos."""
    if total_http == 1:
        return "/*", "default"
    if svc.service_type == ServiceType.WEB and idx == total_http - 1:
        return "/*", "default"
    if svc.service_type == ServiceType.API and svc_id in {"api", "backend"}:
        return "/api/*", "path"
    return f"/{svc_id}/*", "path"


def _build_topology_and_safety(
    *,
    method: str,
    hosting_mode: Literal["auto", "single_server_nginx"],
    components: list[Component],
    services: list[DetectedService],
    service_comp_ids: dict[str, str],
    http_services: list[DetectedService],
    workload_profile: WorkloadProfile | None,
    nginx_id: str | None = None,
) -> tuple[TopologyDesign, DeploymentSafetyDesign]:
    """Deterministically build v1.2 TopologyDesign and DeploymentSafetyDesign."""
    has_rds = any(c.type == ComponentType.RDS for c in components)
    has_redis = any(c.type == ComponentType.ELASTICACHE for c in components)
    sqs_ids = [c.id for c in components if c.type == ComponentType.SQS]
    rds_comps = [c for c in components if c.type == ComponentType.RDS]
    redis_comps = [c for c in components if c.type == ComponentType.ELASTICACHE]
    alb_comp = next((c for c in components if c.type == ComponentType.ALB), None)
    cf_comp = next((c for c in components if c.type == ComponentType.CLOUDFRONT), None)
    by_id = {c.id: c for c in components}

    if method == "static_site":
        cf = cf_comp
        s3 = next((c for c in components if c.type == ComponentType.S3), None)
        routes = (
            [
                IngressRoute(
                    priority=10,
                    match_type="default",
                    path_pattern="/*",
                    target_component_id=cf.id,
                    target_port=443,
                    health_check_path="/",
                )
            ]
            if cf is not None
            else []
        )
        static_links = (
            [
                ServiceLink(
                    source_component_id=cf.id,
                    target_component_id=s3.id,
                    protocol="https",
                    port=443,
                    discovery="managed_endpoint",
                    isolation_note=(
                        "CloudFront accesses private S3 bucket via Origin Access Control."
                    ),
                )
            ]
            if cf is not None and s3 is not None
            else []
        )
        topology = TopologyDesign(
            pattern=TopologyPattern.STATIC_CDN,
            summary=(
                "Static assets hosted in private Amazon S3 and served globally over HTTPS "
                "via CloudFront CDN."
            ),
            multi_service=False,
            multi_server=False,
            ingress_routes=routes,
            service_links=static_links,
            scaling=[],
        )
        safety = DeploymentSafetyDesign(
            zero_downtime_capable=True,
            rollout_strategy=RolloutStrategy.IMMUTABLE_STATIC,
            minimum_healthy_percent=100,
            maximum_percent=200,
            deregistration_delay_sec=0,
            graceful_shutdown_timeout_sec=5,
            health_checks=[],
            rollback=RollbackSpec(
                automatic_rollback=False,
                mechanism="manual",
                failure_triggers=["Broken frontend bundle detected after CloudFront invalidation"],
                max_rollback_time_sec=120,
            ),
            db_migration_policy="not_applicable",
            pre_deploy_checks=[
                "Build static bundle with content-hashed filenames before upload",
                "Keep S3 object versioning enabled for instant rollback",
            ],
            operational_notes=[
                "Upload hashed assets before updating index.html and issuing a "
                "CloudFront invalidation."
            ],
        )
        return topology, safety

    if method == "serverless":
        lambda_comps = [c for c in components if c.type == ComponentType.LAMBDA]
        links: list[ServiceLink] = []
        for lc in lambda_comps:
            for ds_id in (*sqs_ids, *(c.id for c in rds_comps), *(c.id for c in redis_comps)):
                if ds_id in lc.depends_on:
                    proto: Literal["sqs", "redis", "postgres", "mysql", "https"] = (
                        "sqs"
                        if ds_id in sqs_ids
                        else (
                            "redis"
                            if by_id[ds_id].type == ComponentType.ELASTICACHE
                            else "postgres"
                        )
                    )
                    links.append(
                        ServiceLink(
                            source_component_id=lc.id,
                            target_component_id=ds_id,
                            protocol=proto,
                            discovery="queue" if proto == "sqs" else "managed_endpoint",
                            isolation_note=(
                                "Least-privilege IAM role scoped to target resource ARN."
                            ),
                        )
                    )
        topology = TopologyDesign(
            pattern=TopologyPattern.SERVERLESS,
            summary=(
                f"Event/HTTP-driven AWS Lambda topology for {len(lambda_comps)} function(s) "
                "with automatic per-request scaling and zero idle server overhead."
            ),
            multi_service=len(services) > 1,
            multi_server=True,
            ingress_routes=[],
            service_links=links,
            scaling=[],
        )
        safety = DeploymentSafetyDesign(
            zero_downtime_capable=True,
            rollout_strategy=RolloutStrategy.CANARY,
            minimum_healthy_percent=100,
            maximum_percent=200,
            deregistration_delay_sec=15,
            graceful_shutdown_timeout_sec=15,
            health_checks=[],
            rollback=RollbackSpec(
                automatic_rollback=True,
                mechanism="lambda_alias_revert",
                failure_triggers=[
                    "CloudWatch error rate alarm breached during weighted alias shift",
                    "Function throttle or timeout spike",
                ],
                max_rollback_time_sec=60,
            ),
            db_migration_policy="expand_and_contract" if has_rds else "not_applicable",
            pre_deploy_checks=[
                "Publish immutable Lambda version before shifting live alias traffic",
                "Verify CloudWatch rollback alarm is attached to alias deployment",
            ],
            operational_notes=[
                "Shift traffic progressively across Lambda alias weights "
                "(e.g. 10% -> 100%) for zero-downtime updates."
            ],
        )
        return topology, safety

    ordered_http = [
        *[s for s in http_services if s.service_type != ServiceType.WEB],
        *[s for s in http_services if s.service_type == ServiceType.WEB],
    ]

    routes = []
    health_checks: list[HealthCheckSpec] = []
    for idx, svc in enumerate(ordered_http):
        cid = service_comp_ids[svc.name]
        path_pat, match_type = _service_route_path(svc, cid, idx, len(ordered_http))
        port = svc.port or 8000
        hpath = svc.health_endpoint or "/"
        routes.append(
            IngressRoute(
                priority=(idx + 1) * 10,
                match_type=match_type,
                path_pattern=path_pat,
                target_component_id=cid,
                target_port=port,
                health_check_path=hpath,
            )
        )
        health_checks.append(
            HealthCheckSpec(
                component_id=cid,
                protocol="HTTP",
                path=hpath,
                port=port,
                interval_sec=15,
                timeout_sec=5,
                healthy_threshold=2,
                unhealthy_threshold=3,
                startup_grace_period_sec=30 if hosting_mode == "single_server_nginx" else 60,
            )
        )

    links = []
    for svc in services:
        cid = service_comp_ids[svc.name]
        for rc in rds_comps:
            eng = str(rc.config.get("engine") or "postgres").lower()
            is_mysql = "mysql" in eng or "mariadb" in eng
            links.append(
                ServiceLink(
                    source_component_id=cid,
                    target_component_id=rc.id,
                    protocol="mysql" if is_mysql else "postgres",
                    port=3306 if is_mysql else 5432,
                    discovery="managed_endpoint",
                    isolation_note=(
                        "Private subnets only; RDS SG allows ingress strictly from app SG."
                    ),
                )
            )
        for cc in redis_comps:
            links.append(
                ServiceLink(
                    source_component_id=cid,
                    target_component_id=cc.id,
                    protocol="redis",
                    port=6379,
                    discovery="managed_endpoint",
                    isolation_note=(
                        "Private VPC cache tier; ElastiCache SG restricted to compute SG."
                    ),
                )
            )
        for qid in sqs_ids:
            links.append(
                ServiceLink(
                    source_component_id=cid,
                    target_component_id=qid,
                    protocol="sqs",
                    discovery="queue",
                    isolation_note=(
                        "Decoupled async queue with IAM least-privilege Send/Receive policy."
                    ),
                )
            )

    if hosting_mode == "single_server_nginx" and nginx_id is not None:
        upstreams: list[NginxUpstream] = []
        scaling: list[ScalingSpec] = []
        for svc in services:
            cid = service_comp_ids[svc.name]
            port = svc.port or 8000
            if svc in http_services:
                upstreams.append(
                    NginxUpstream(
                        name=f"{re.sub(r'[^a-z0-9_-]+', '_', cid)}_upstream"[:64],
                        target_component_id=cid,
                        backends=[f"127.0.0.1:{port}", f"127.0.0.1:{port + 1}"],
                        load_balancing="least_conn",
                        max_fails=3,
                        fail_timeout_sec=30,
                    )
                )
                links.append(
                    ServiceLink(
                        source_component_id=nginx_id,
                        target_component_id=cid,
                        protocol="http",
                        port=port,
                        discovery="localhost_upstream",
                        isolation_note=(
                            "App binds strictly to 127.0.0.1; firewall/SG exposes "
                            "only Nginx ports 80/443."
                        ),
                    )
                )
            scaling.append(
                ScalingSpec(
                    component_id=cid,
                    min_instances=1,
                    desired_instances=1,
                    max_instances=1,
                    availability_zones=1,
                    placement_strategy="single_host",
                    scaling_metric="none",
                    target_value=None,
                    stateless_required=False,
                    session_state_store=(
                        "redis_elasticache"
                        if has_redis
                        else ("rds" if has_rds else "none_stateless")
                    ),
                    shared_storage_note=(
                        "Single EC2 host: vertical scaling or moving behind an ALB + 2nd host "
                        "is required for host-level HA."
                    ),
                )
            )
        reverse_proxy = NginxProxySpec(
            mode="single_server_reverse_proxy",
            listen_ports=[80, 443],
            tls_termination="lets_encrypt_certbot",
            http_to_https_redirect=True,
            gzip_enabled=True,
            client_max_body_size="10m",
            proxy_read_timeout_sec=60,
            upstreams=upstreams
            or [
                NginxUpstream(
                    name="app_upstream",
                    target_component_id=service_comp_ids[services[0].name],
                    backends=["127.0.0.1:8000", "127.0.0.1:8001"],
                )
            ],
            zero_downtime_reload_cmd="nginx -t && nginx -s reload",
        )
        topology = TopologyDesign(
            pattern=TopologyPattern.SINGLE_SERVER_NGINX,
            summary=(
                "Single-server EC2 host running Nginx reverse proxy on ports 80/443 in front of "
                f"{len(services)} local service(s) with blue/green upstream slots for "
                "graceful updates."
            ),
            multi_service=len(services) > 1,
            multi_server=False,
            ingress_routes=routes,
            service_links=links,
            scaling=scaling,
            reverse_proxy=reverse_proxy,
        )
        safety = DeploymentSafetyDesign(
            zero_downtime_capable=True,
            rollout_strategy=RolloutStrategy.NGINX_RELOAD,
            minimum_healthy_percent=100,
            maximum_percent=200,
            deregistration_delay_sec=30,
            graceful_shutdown_timeout_sec=30,
            health_checks=health_checks,
            rollback=RollbackSpec(
                automatic_rollback=True,
                mechanism="nginx_upstream_revert",
                failure_triggers=[
                    "New slot fails localhost health probe before Nginx upstream switch",
                    "nginx -t configuration validation fails",
                ],
                max_rollback_time_sec=30,
            ),
            db_migration_policy="pre_deploy_backward_compatible" if has_rds else "not_applicable",
            pre_deploy_checks=[
                "Start new revision on standby localhost port and verify HTTP 200 health check",
                "Run `nginx -t` syntax validation before `nginx -s reload`",
            ],
            operational_notes=[
                "Nginx graceful reload drains in-flight requests on old workers while "
                "routing new requests to the updated upstream port.",
                "Single-host topology gives zero-downtime app updates; add a second "
                "EC2 host + ALB for host-failure HA.",
            ],
        )
        return topology, safety

    web_svcs = [s for s in http_services if s.service_type == ServiceType.WEB]
    api_svcs = [s for s in http_services if s.service_type == ServiceType.API]
    for web_s in web_svcs:
        for api_s in api_svcs:
            links.append(
                ServiceLink(
                    source_component_id=service_comp_ids[web_s.name],
                    target_component_id=service_comp_ids[api_s.name],
                    protocol="http",
                    port=api_s.port or 8000,
                    discovery="ecs_service_connect",
                    isolation_note=(
                        "Private VPC communication via ECS Service Connect; API SG "
                        "restricts ingress to ALB and web SG."
                    ),
                )
            )
    if alb_comp is not None:
        if cf_comp is not None:
            links.append(
                ServiceLink(
                    source_component_id=cf_comp.id,
                    target_component_id=alb_comp.id,
                    protocol="https",
                    port=443,
                    discovery="managed_endpoint",
                    isolation_note=(
                        "CloudFront caches static/cacheable responses at edge locations and "
                        "forwards dynamic traffic to the ALB."
                    ),
                )
            )
        for svc in http_services:
            links.append(
                ServiceLink(
                    source_component_id=alb_comp.id,
                    target_component_id=service_comp_ids[svc.name],
                    protocol="http",
                    port=svc.port or 8000,
                    discovery="internal_alb",
                    isolation_note=(
                        "ALB forwards healthy traffic only; ECS task SG accepts "
                        "ingress solely from ALB SG."
                    ),
                )
            )

    wp_ratio = workload_profile.peak_to_avg_ratio if workload_profile else 1.0
    scaling = []
    any_multi_server = False
    for svc in services:
        cid = service_comp_ids[svc.name]
        comp = by_id[cid]
        min_i = int(str(comp.config.get("min_capacity") or comp.config.get("desired_count") or 1))
        des_i = int(str(comp.config.get("desired_count") or min_i))
        max_i = max(des_i, int(str(comp.config.get("max_capacity") or des_i)))
        if max_i > 1 or des_i > 1:
            any_multi_server = True
        is_worker = svc.service_type in {ServiceType.WORKER, ServiceType.CRON}
        metric: Literal[
            "cpu_utilization", "memory_utilization", "alb_request_count", "sqs_queue_depth", "none"
        ] = (
            "sqs_queue_depth"
            if (is_worker and sqs_ids)
            else ("alb_request_count" if (not is_worker and wp_ratio >= 4.0) else "cpu_utilization")
        )
        target_val = 100.0 if metric in {"sqs_queue_depth", "alb_request_count"} else 70.0
        session_store: Literal[
            "none_stateless", "redis_elasticache", "rds", "alb_sticky_sessions"
        ] = "redis_elasticache" if has_redis else ("rds" if has_rds else "none_stateless")
        storage_note = (
            "Multiple instances/tasks share traffic across 2 AZs: keep containers stateless; store "
            "uploads in S3 and sessions in Redis/RDS instead of local disk."
            if max_i > 1
            else (
                "Baseline 1-task setup; keep the app stateless so scaling desired_count >= 2 "
                "across 2 AZs requires no code changes."
            )
        )
        scaling.append(
            ScalingSpec(
                component_id=cid,
                min_instances=min_i,
                desired_instances=des_i,
                max_instances=max_i,
                availability_zones=2,
                placement_strategy="spread_across_az",
                scaling_metric=metric,
                target_value=target_val,
                scale_out_cooldown_sec=60,
                scale_in_cooldown_sec=300,
                stateless_required=True,
                session_state_store=session_store,
                shared_storage_note=storage_note,
            )
        )

    is_multi_service = len(services) > 1
    pattern = (
        TopologyPattern.MULTI_SERVICE_ALB if is_multi_service else TopologyPattern.MULTI_INSTANCE_HA
    )
    summary = (
        f"Multi-service ECS Fargate topology ({len(services)} services: {len(http_services)} HTTP "
        f"behind ALB path routing + {len(services) - len(http_services)} worker(s)) "
        "spread across 2 Availability Zones."
        if is_multi_service
        else (
            f"Horizontally scalable ECS Fargate topology for {services[0].name} behind an "
            "Application Load Balancer across 2 Availability Zones "
            f"({scaling[0].min_instances}-{scaling[0].max_instances} tasks)."
        )
    )
    topology = TopologyDesign(
        pattern=pattern,
        summary=summary[:500],
        multi_service=is_multi_service,
        multi_server=any_multi_server,
        ingress_routes=routes,
        service_links=links,
        scaling=scaling,
        reverse_proxy=None,
    )

    high_sla = bool(workload_profile and workload_profile.availability_target >= 99.95)
    rollout = RolloutStrategy.BLUE_GREEN if high_sla else RolloutStrategy.ROLLING
    notes = [
        "ECS starts replacement tasks (max 200%), verifies ALB health checks, drains old "
        "tasks for 30s, then sends SIGTERM (min healthy 100%).",
    ]
    if any(s.min_instances == 1 for s in scaling):
        notes.append(
            "Zero-downtime updates work with 1 baseline task via 100%/200% rolling surge; "
            "raise min_instances >= 2 for AZ-failure resilience."
        )
    if has_rds:
        notes.append(
            "Use expand-and-contract DB migrations so old and new containers can run "
            "concurrently during rollout."
        )
    safety = DeploymentSafetyDesign(
        zero_downtime_capable=True,
        rollout_strategy=rollout,
        minimum_healthy_percent=100,
        maximum_percent=200,
        deregistration_delay_sec=30,
        graceful_shutdown_timeout_sec=30,
        health_checks=health_checks,
        rollback=RollbackSpec(
            automatic_rollback=True,
            mechanism="alb_target_group_revert" if high_sla else "ecs_circuit_breaker",
            failure_triggers=[
                "New task fails ALB health check threshold",
                "Task exits or crash-loops before reaching steady state",
            ],
            max_rollback_time_sec=180,
        ),
        db_migration_policy="expand_and_contract" if has_rds else "not_applicable",
        pre_deploy_checks=[
            "OpenTofu/Terraform plan verified and human-approved",
            "Container image pinned by immutable digest",
            *(
                ["Schema migration verified backward-compatible with active app version"]
                if has_rds
                else []
            ),
        ],
        operational_notes=notes,
    )
    return topology, safety


def _elasticache_config(
    engine: str,
    *,
    wp_users: int,
    wp_multi_az: bool,
) -> dict[str, str | int | float | bool | list[str] | None]:
    """Compute ElastiCache node size, count, Multi-AZ failover, and encryption settings."""
    norm_engine = "memcached" if engine == "memcached" else "redis"
    node_type = (
        "cache.t4g.medium"
        if wp_users > 250_000
        else ("cache.t4g.small" if wp_users > 50_000 else "cache.t4g.micro")
    )
    if norm_engine == "redis":
        multi_az = bool(wp_multi_az or wp_users > 50_000)
        num_nodes = 2 if multi_az else 1
    else:
        multi_az = False
        num_nodes = 2 if (wp_multi_az or wp_users > 50_000) else 1
    return {
        "engine": norm_engine,
        "node_type": node_type,
        "num_cache_nodes": num_nodes,
        "multi_az": multi_az,
        "at_rest_encryption": True,
        "transit_encryption": True,
        "eviction_policy": "allkeys-lru",
        "default_ttl_sec": 300,
    }


def _build_caching_design(
    *,
    method: str,
    components: list[Component],
    report: AnalysisReport,
    workload_profile: WorkloadProfile | None,
) -> CachingDesign:
    """Build explicit CachingDesign metadata explaining why caching layers exist or were skipped."""
    layers: list[CacheLayerSpec] = []
    has_rds_store = any(d.engine in {"postgresql", "mysql", "mariadb"} for d in report.data_stores)
    detected_caches = {d.engine for d in report.data_stores if d.engine in {"redis", "memcached"}}
    wp_users = workload_profile.expected_users if workload_profile else 1000
    wp_ratio = workload_profile.peak_to_avg_ratio if workload_profile else 1.0

    for comp in components:
        if comp.type == ComponentType.ELASTICACHE:
            eng = str(comp.config.get("engine") or "redis").lower()
            norm_eng: Literal["redis", "memcached"] = "memcached" if eng == "memcached" else "redis"
            multi_az = bool(comp.config.get("multi_az"))
            num_nodes = max(
                1, int(str(comp.config.get("num_cache_nodes") or (2 if multi_az else 1)))
            )
            if norm_eng == "redis" and multi_az and num_nodes < 2:
                num_nodes = 2
            node_type = str(comp.config.get("node_type") or "cache.t4g.micro")
            ttl_sec = int(str(comp.config.get("default_ttl_sec") or 300))
            eviction = str(comp.config.get("eviction_policy") or "allkeys-lru")
            evict_lit: Literal[
                "allkeys-lru", "volatile-lru", "allkeys-lfu", "noeviction", "ttl_based"
            ] = (
                eviction  # type: ignore[assignment]
                if eviction
                in {"allkeys-lru", "volatile-lru", "allkeys-lfu", "noeviction", "ttl_based"}
                else "allkeys-lru"
            )
            use_cases = (
                ["object_cache", "hot_read_offload"]
                if norm_eng == "memcached"
                else ["db_query_cache", "shared_session_store", "rate_limiting"]
            )
            why_trigger = (
                f"Detected {norm_eng} in repository data stores"
                if norm_eng in detected_caches
                else (
                    f"Auto-recommended for {wp_users:,} users ({wp_ratio}x peak) to offload "
                    "relational database reads and keep containers stateless"
                )
            )
            az_label = "Multi-AZ failover" if (multi_az and norm_eng == "redis") else "single-AZ"
            layers.append(
                CacheLayerSpec(
                    component_id=comp.id,
                    layer="in_memory_elasticache",
                    engine=norm_eng,
                    node_type=node_type,
                    num_nodes=num_nodes,
                    multi_az=multi_az if norm_eng == "redis" else False,
                    eviction_policy=evict_lit,
                    default_ttl_sec=ttl_sec,
                    encryption_at_rest=bool(comp.config.get("at_rest_encryption", True)),
                    encryption_in_transit=bool(comp.config.get("transit_encryption", True)),
                    use_cases=use_cases,
                    rationale=(
                        f"{why_trigger}; sized as {num_nodes}x {node_type} "
                        f"({az_label}) [WAF-PERF-01]."
                    )[:400],
                )
            )
        elif comp.type == ComponentType.CLOUDFRONT:
            origin_type = str(comp.config.get("origin_type") or "s3")
            ttl_sec = int(str(comp.config.get("default_ttl_sec") or 300))
            layers.append(
                CacheLayerSpec(
                    component_id=comp.id,
                    layer="cdn_cloudfront",
                    engine="cloudfront",
                    node_type=None,
                    num_nodes=1,
                    multi_az=True,
                    eviction_policy="ttl_based",
                    default_ttl_sec=ttl_sec,
                    encryption_at_rest=True,
                    encryption_in_transit=True,
                    use_cases=(
                        ["static_assets", "global_edge_tls"]
                        if origin_type == "s3"
                        else ["web_edge_cache", "static_asset_offload", "global_edge_tls"]
                    ),
                    rationale=(
                        "Serves static site assets from private S3 via Origin Access "
                        "Control [WAF-SEC-03]."
                        if origin_type == "s3"
                        else (
                            f"Caches public web assets and cacheable HTTP responses at edge "
                            f"locations in front of the ALB for {wp_users:,} users."
                        )
                    )[:400],
                )
            )

    if not layers:
        reason = (
            "Serverless <1K user workload omits fixed-cost ElastiCache to preserve "
            "pay-per-request economics [WAF-COST-01]."
            if method == "serverless"
            else (
                "Single-server Nginx setup keeps caching optional until multi-server scaling or "
                "high read volume justifies managed ElastiCache."
                if method == "single_server_nginx"
                else (
                    "Baseline workload (<10K users, <4x peak, no Redis/Memcached detected) omits "
                    "managed caching to avoid unnecessary fixed monthly cost."
                )
            )
        )
        return CachingDesign(
            enabled=False,
            decision_rationale=reason[:500],
            layers=[],
            invalidation_strategy="not_applicable",
            cache_aside_notes=[],
        )

    has_mem = any(layer.layer == "in_memory_elasticache" for layer in layers)
    has_cdn = any(layer.layer == "cdn_cloudfront" for layer in layers)
    if has_mem and has_cdn:
        inv_strategy: Literal[
            "ttl_only",
            "write_through_or_event_invalidation",
            "versioned_assets_and_path_invalidation",
            "not_applicable",
        ] = "write_through_or_event_invalidation"
        summary = (
            "Two-tier caching enabled: CloudFront CDN offloads public edge/static traffic while "
            "ElastiCache reduces database read load and shares session state across tasks."
        )
    elif has_cdn:
        inv_strategy = "versioned_assets_and_path_invalidation"
        summary = (
            "Edge CDN caching enabled via CloudFront with content-hashed assets and targeted "
            "path invalidation on deploy."
        )
    else:
        inv_strategy = "write_through_or_event_invalidation" if has_rds_store else "ttl_only"
        summary = (
            "In-memory ElastiCache enabled to absorb database read spikes, hold shared session "
            "state, and keep compute containers stateless."
        )

    notes: list[str] = []
    if has_mem:
        notes.append(
            "Use cache-aside reads with bounded TTLs and invalidate/update keys on DB writes to "
            "avoid stale data."
        )
    if has_cdn:
        notes.append(
            "Set Cache-Control headers (long max-age for hashed assets, short/no-store for API "
            "and auth responses)."
        )

    return CachingDesign(
        enabled=True,
        decision_rationale=summary[:500],
        layers=layers,
        invalidation_strategy=inv_strategy,
        cache_aside_notes=notes,
    )


def _build_storage_and_memory(
    *,
    method: str,
    hosting_mode: Literal["auto", "single_server_nginx"],
    components: list[Component],
    report: AnalysisReport,
    topology: TopologyDesign | None,
) -> StorageMemoryDesign:
    """Build explicit disk/storage choices, RAM profiles, and local-disk-write warnings."""
    volumes: list[StorageVolumeSpec] = []
    memory_profiles: list[MemorySizingSpec] = []
    warnings: list[str] = []

    has_sqlite = any(d.engine == "sqlite" for d in report.data_stores)
    has_s3 = any(c.type == ComponentType.S3 for c in components)
    has_efs = any(c.type == ComponentType.EFS for c in components)
    multi_server = bool(topology and topology.multi_server)

    for comp in components:
        if comp.type == ComponentType.RDS:
            sgb = int(str(comp.config.get("storage_gb") or 20))
            iops = int(str(comp.config.get("iops") or (3000 if sgb < 400 else 6000)))
            tput = int(str(comp.config.get("throughput_mbps") or (125 if sgb < 400 else 250)))
            volumes.append(
                StorageVolumeSpec(
                    component_id=comp.id,
                    storage_kind="rds_gp3",
                    mount_or_purpose="Managed relational database data & WAL storage",
                    size_gb=sgb,
                    iops=iops,
                    throughput_mbps=tput,
                    encrypted=bool(comp.config.get("storage_encrypted", True)),
                    shared_across_instances=False,
                    durability="persistent",
                    rationale=(
                        f"Amazon RDS gp3 storage ({sgb} GB, {iops} IOPS, {tput} MB/s) sized "
                        "from baseline + 12 months of monthly data growth."
                    ),
                )
            )
        elif comp.type == ComponentType.S3:
            sgb = int(str(comp.config.get("storage_gb") or 20))
            purpose = (
                "Compiled static frontend assets"
                if method == "static_site"
                else "Durable user uploads, media, and off-host object storage"
            )
            volumes.append(
                StorageVolumeSpec(
                    component_id=comp.id,
                    storage_kind="s3_object",
                    mount_or_purpose=purpose,
                    size_gb=sgb,
                    encrypted=True,
                    shared_across_instances=True,
                    durability="persistent",
                    rationale=(
                        "Amazon S3 keeps files off server/container disks so instances stay "
                        "stateless and durable across restarts [WAF-SEC-03]."
                    ),
                )
            )
        elif comp.type == ComponentType.EFS:
            sgb = int(str(comp.config.get("storage_gb") or 20))
            volumes.append(
                StorageVolumeSpec(
                    component_id=comp.id,
                    storage_kind="efs_shared",
                    mount_or_purpose="/mnt/efs shared POSIX filesystem across tasks",
                    size_gb=sgb,
                    encrypted=bool(comp.config.get("encrypted", True)),
                    shared_across_instances=True,
                    durability="persistent",
                    rationale=(
                        "Amazon EFS provides a shared POSIX network filesystem across multiple "
                        "containers and Availability Zones."
                    ),
                )
            )
        elif comp.type == ComponentType.ECS_SERVICE:
            eph_gb = int(str(comp.config.get("ephemeral_storage_gb") or 21))
            cpu_u = int(str(comp.config.get("cpu") or 256))
            mem_mib = int(str(comp.config.get("memory") or 512))
            vcpu_str = f"{cpu_u / 1024:.2f}".rstrip("0").rstrip(".")
            volumes.append(
                StorageVolumeSpec(
                    component_id=comp.id,
                    storage_kind="fargate_ephemeral",
                    mount_or_purpose="container scratch space and writable layer (ephemeral)",
                    size_gb=eph_gb,
                    encrypted=True,
                    shared_across_instances=False,
                    durability="ephemeral",
                    rationale=(
                        f"Fargate {eph_gb} GiB ephemeral disk is wiped on task stop/redeploy; "
                        "never store persistent uploads or databases here."
                    ),
                )
            )
            memory_profiles.append(
                MemorySizingSpec(
                    component_id=comp.id,
                    compute_kind="ecs_fargate",
                    allocated_memory_mib=mem_mib,
                    cpu_units_or_vcpu=f"{cpu_u} CPU ({vcpu_str} vCPU)",
                    oom_headroom_note=(
                        "ECS hard-kills containers at allocated_memory_mib (OOMKilled exit 137); "
                        "keep heap/worker pool <= 75% of RAM."
                    ),
                    swap_policy="disabled_container",
                    rationale=(
                        f"Snapped to valid Fargate tier ({cpu_u} CPU / {mem_mib} MiB) from "
                        "runtime, stack, and peak RPS."
                    ),
                )
            )
        elif comp.type == ComponentType.EC2:
            itype = str(comp.config.get("instance_type") or "t4g.micro")
            mem_mib = int(str(comp.config.get("memory_mib") or _EC2_MEMORY_MIB.get(itype, 1024)))
            root_gb = int(str(comp.config.get("root_volume_size_gb") or 20))
            iops = int(str(comp.config.get("root_volume_iops") or 3000))
            tput = int(str(comp.config.get("root_volume_throughput_mbps") or 125))
            volumes.append(
                StorageVolumeSpec(
                    component_id=comp.id,
                    storage_kind="ebs_gp3",
                    mount_or_purpose="/ root OS, Docker images, and bounded logs (EBS gp3)",
                    size_gb=root_gb,
                    iops=iops,
                    throughput_mbps=tput,
                    encrypted=bool(comp.config.get("root_volume_encrypted", True)),
                    shared_across_instances=False,
                    durability="persistent",
                    rationale=(
                        f"Encrypted gp3 EBS root disk ({root_gb} GB, {iops} IOPS) attached to "
                        "this single EC2 host (not shared across hosts)."
                    ),
                )
            )
            memory_profiles.append(
                MemorySizingSpec(
                    component_id=comp.id,
                    compute_kind="ec2",
                    allocated_memory_mib=mem_mib,
                    cpu_units_or_vcpu=itype,
                    oom_headroom_note=(
                        "Docker --memory cap leaves >=25% host RAM free for OS, Nginx, and SSH "
                        "during blue/green reloads."
                    ),
                    swap_policy="ec2_zram_or_swap_optional",
                    rationale=f"EC2 instance {itype} ({mem_mib} MiB RAM) sized for stack & host.",
                )
            )
        elif comp.type == ComponentType.LAMBDA:
            mem_mb = int(str(comp.config.get("memory_mb") or 512))
            memory_profiles.append(
                MemorySizingSpec(
                    component_id=comp.id,
                    compute_kind="lambda",
                    allocated_memory_mib=mem_mb,
                    cpu_units_or_vcpu="proportional to memory",
                    oom_headroom_note=(
                        "Ephemeral scratch storage is limited to 512 MB; Lambda scales CPU "
                        "proportionally with memory_mb."
                    ),
                    swap_policy="disabled_serverless",
                    rationale=f"AWS Lambda configured with {mem_mb} MiB RAM for runtime & imports.",
                )
            )

    if has_sqlite:
        warnings.append(
            "SQLite detected: writing a database file to local disk causes data loss on "
            "container restarts and split-brain across multiple instances; migrate to Amazon RDS."
        )
    if hosting_mode == "single_server_nginx" and not has_s3:
        warnings.append(
            "Single EC2 EBS disk is not shared across hosts: move user uploads to Amazon S3 "
            "before scaling out behind an Application Load Balancer."
        )
    elif multi_server and not has_s3 and not has_efs and method == "container":
        warnings.append(
            "Multi-task containers use ephemeral local disk: write user uploads to S3 (or shared "
            "POSIX files to EFS) and stream logs to CloudWatch instead of local files."
        )

    if method == "static_site":
        policy = (
            "Static site assets live in durable Amazon S3; no mutable server disk writes exist."
        )
    elif hosting_mode == "single_server_nginx":
        policy = (
            "EC2 uses an encrypted gp3 EBS root volume with bounded Docker logs (20m x 5 files); "
            "store durable user uploads in S3 and state in RDS/Redis."
        )
    elif method == "serverless":
        policy = (
            "Lambda /tmp is strictly ephemeral per execution environment; persist state in "
            "DynamoDB/RDS and files in S3."
        )
    else:
        policy = (
            "Container local storage is ephemeral and wiped on every rollout or scale-in: persist "
            "database state in RDS, objects in S3, and shared POSIX files in EFS."
        )

    summary = (
        f"Configured {len(volumes)} storage volume(s) and {len(memory_profiles)} memory "
        f"profile(s); {len(warnings)} local-disk warning(s)."
    )
    return StorageMemoryDesign(
        volumes=volumes,
        memory_profiles=memory_profiles,
        local_disk_write_policy=policy[:500],
        local_disk_warnings=warnings,
        summary=summary[:500],
    )


def _alarm_id(prefix: str, comp_id: str) -> str:
    return f"cp-{comp_id}-{prefix}"[:64]


def _build_deployment_manager(
    *,
    method: str,
    hosting_mode: Literal["auto", "single_server_nginx"],
    components: list[Component],
    deployment_safety: DeploymentSafetyDesign,
) -> DeploymentManagerDesign:
    """Build release versioning, concurrency lock, and live CloudWatch monitoring design."""
    alarms: list[RolloutAlarmSpec] = []
    if method == "static_site":
        cf = next(c for c in components if c.type == ComponentType.CLOUDFRONT)
        alarms.append(
            RolloutAlarmSpec(
                alarm_name=_alarm_id("cf-5xx", cf.id),
                component_id=cf.id,
                namespace="AWS/CloudFront",
                metric_name="5xxErrorRate",
                statistic="Average",
                comparison_operator="GreaterThanThreshold",
                threshold=1.0,
                period_sec=60,
                evaluation_periods=2,
                triggers_rollback=True,
                rationale="Roll back CloudFront/S3 release if origin 5xx error rate exceeds 1%.",
            )
        )
        return DeploymentManagerDesign(
            controller="s3_cloudfront_release_manager",
            concurrency_lock="cicd_environment_lock_no_cancel",
            versioning=ReleaseVersioningSpec(
                artifact_tagging="content_hashed_s3_versioning",
                forbid_mutable_latest_tag=True,
                versioned_runtime_unit="s3_versioned_manifest",
                retained_previous_versions=10,
                immutable_artifact_store="s3_versioned_bucket",
                rollback_target_note=(
                    "S3 object versioning retains prior asset manifests for instant pointer revert."
                ),
            ),
            rollout_alarms=alarms,
            bake_time_sec=60,
            alarm_rollback_enabled=True,
            post_deploy_verification=[
                "Verify CloudFront distribution serves HTTP 200 for /index.html",
                "Confirm 5xxErrorRate alarm remains OK during 60s bake window",
            ],
            summary=(
                "Versioned S3 + CloudFront release manager with CI concurrency lock and "
                "5xx edge error monitoring."
            ),
        )

    if method == "serverless":
        for fn in (c for c in components if c.type == ComponentType.LAMBDA):
            alarms.extend(
                [
                    RolloutAlarmSpec(
                        alarm_name=_alarm_id("err", fn.id),
                        component_id=fn.id,
                        namespace="AWS/Lambda",
                        metric_name="Errors",
                        statistic="Sum",
                        comparison_operator="GreaterThanOrEqualToThreshold",
                        threshold=1.0,
                        period_sec=60,
                        evaluation_periods=1,
                        triggers_rollback=True,
                        rationale=(
                            "Abort CodeDeploy canary alias shift immediately on any Lambda error."
                        ),
                    ),
                    RolloutAlarmSpec(
                        alarm_name=_alarm_id("dur", fn.id),
                        component_id=fn.id,
                        namespace="AWS/Lambda",
                        metric_name="Duration",
                        statistic="Average",
                        comparison_operator="GreaterThanThreshold",
                        threshold=3000.0,
                        period_sec=60,
                        evaluation_periods=2,
                        triggers_rollback=False,
                        rationale="Monitor p50 Lambda latency regression during canary shift.",
                    ),
                ]
            )
        return DeploymentManagerDesign(
            controller="aws_codedeploy_lambda_canary",
            concurrency_lock="codedeploy_deployment_group_lock",
            versioning=ReleaseVersioningSpec(
                artifact_tagging="lambda_immutable_version",
                forbid_mutable_latest_tag=True,
                versioned_runtime_unit="lambda_published_version_alias",
                retained_previous_versions=5,
                immutable_artifact_store="lambda_versions",
                rollback_target_note=(
                    "Live Lambda alias shifts between immutable numbered versions; previous "
                    "version stays warm for instant alias revert."
                ),
            ),
            rollout_alarms=alarms,
            bake_time_sec=180,
            alarm_rollback_enabled=True,
            post_deploy_verification=[
                "Publish immutable numbered Lambda version before updating live alias",
                "Watch CloudWatch Errors alarm across 180s CodeDeploy canary bake window",
            ],
            summary=(
                "AWS CodeDeploy canary manager shifting immutable Lambda versions with "
                "alarm-backed instant alias rollback."
            ),
        )

    if hosting_mode == "single_server_nginx":
        for host in (c for c in components if c.type == ComponentType.EC2):
            alarms.append(
                RolloutAlarmSpec(
                    alarm_name=_alarm_id("cpu", host.id),
                    component_id=host.id,
                    namespace="AWS/EC2",
                    metric_name="CPUUtilization",
                    statistic="Average",
                    comparison_operator="GreaterThanThreshold",
                    threshold=85.0,
                    period_sec=60,
                    evaluation_periods=2,
                    triggers_rollback=True,
                    rationale=(
                        "Alert and revert Nginx upstream slot if host CPU spikes above 85% "
                        "after reload."
                    ),
                )
            )
        return DeploymentManagerDesign(
            controller="systemd_nginx_release_manager",
            concurrency_lock="host_flock_release_lock",
            versioning=ReleaseVersioningSpec(
                artifact_tagging="git_sha_and_digest",
                forbid_mutable_latest_tag=True,
                versioned_runtime_unit="systemd_release_symlink_slot",
                retained_previous_versions=5,
                immutable_artifact_store="ecr_immutable_tags",
                rollback_target_note=(
                    "Keep the prior Git SHA container slot and systemd env release ready for "
                    "instant Nginx upstream revert."
                ),
            ),
            rollout_alarms=alarms,
            bake_time_sec=60,
            alarm_rollback_enabled=True,
            post_deploy_verification=[
                "Pin container image by Git SHA (never :latest) under host flock lock",
                "Verify localhost health endpoint and CloudWatch CPU alarm after Nginx reload",
            ],
            summary=(
                "Host release manager with flock deployment lock, Git SHA container pinning, "
                "and CloudWatch CPU rollback guard."
            ),
        )

    is_bg = deployment_safety.rollout_strategy == RolloutStrategy.BLUE_GREEN
    alb = next((c for c in components if c.type == ComponentType.ALB), None)
    if alb is not None:
        alarms.extend(
            [
                RolloutAlarmSpec(
                    alarm_name=_alarm_id("5xx", alb.id),
                    component_id=alb.id,
                    namespace="AWS/ApplicationELB",
                    metric_name="HTTPCode_Target_5XX_Count",
                    statistic="Sum",
                    comparison_operator="GreaterThanOrEqualToThreshold",
                    threshold=5.0,
                    period_sec=60,
                    evaluation_periods=1,
                    triggers_rollback=True,
                    rationale=(
                        "Trigger automatic rollback if 5XX target responses reach 5 in 1 minute."
                    ),
                ),
                RolloutAlarmSpec(
                    alarm_name=_alarm_id("unhealthy", alb.id),
                    component_id=alb.id,
                    namespace="AWS/ApplicationELB",
                    metric_name="UnHealthyHostCount",
                    statistic="Maximum",
                    comparison_operator="GreaterThanOrEqualToThreshold",
                    threshold=1.0,
                    period_sec=60,
                    evaluation_periods=2,
                    triggers_rollback=True,
                    rationale="Roll back if any ALB target remains unhealthy across 2 minutes.",
                ),
                RolloutAlarmSpec(
                    alarm_name=_alarm_id("latency", alb.id),
                    component_id=alb.id,
                    namespace="AWS/ApplicationELB",
                    metric_name="TargetResponseTime",
                    statistic="Average",
                    comparison_operator="GreaterThanThreshold",
                    threshold=2.0,
                    period_sec=60,
                    evaluation_periods=2,
                    triggers_rollback=False,
                    rationale="Watch average ALB response latency (>2s) during live rollout.",
                ),
            ]
        )
    for ecs in (c for c in components if c.type == ComponentType.ECS_SERVICE):
        alarms.extend(
            [
                RolloutAlarmSpec(
                    alarm_name=_alarm_id("cpu", ecs.id),
                    component_id=ecs.id,
                    namespace="AWS/ECS",
                    metric_name="CPUUtilization",
                    statistic="Average",
                    comparison_operator="GreaterThanThreshold",
                    threshold=85.0,
                    period_sec=60,
                    evaluation_periods=2,
                    triggers_rollback=True,
                    rationale=(
                        f"Roll back ECS service '{ecs.id}' if CPU exceeds 85% during rollout."
                    ),
                ),
                RolloutAlarmSpec(
                    alarm_name=_alarm_id("mem", ecs.id),
                    component_id=ecs.id,
                    namespace="AWS/ECS",
                    metric_name="MemoryUtilization",
                    statistic="Average",
                    comparison_operator="GreaterThanThreshold",
                    threshold=85.0,
                    period_sec=60,
                    evaluation_periods=2,
                    triggers_rollback=True,
                    rationale=(
                        f"Roll back ECS service '{ecs.id}' if memory exceeds 85% (OOM risk)."
                    ),
                ),
            ]
        )

    return DeploymentManagerDesign(
        controller="aws_codedeploy_blue_green" if is_bg else "ecs_deployment_controller",
        concurrency_lock=(
            "codedeploy_deployment_group_lock" if is_bg else "ecs_single_active_deployment"
        ),
        versioning=ReleaseVersioningSpec(
            artifact_tagging="git_sha_and_digest",
            forbid_mutable_latest_tag=True,
            versioned_runtime_unit="ecs_task_definition_revision",
            retained_previous_versions=5,
            immutable_artifact_store="ecr_immutable_tags",
            rollback_target_note=(
                "ECR immutable tags + versioned ECS task definition revisions keep the last 5 "
                "releases ready for instant rollback via PREVIOUS_<ENV>_IMAGE_DIGEST."
            ),
        ),
        rollout_alarms=alarms,
        bake_time_sec=300 if is_bg else 120,
        alarm_rollback_enabled=True,
        post_deploy_verification=[
            "Confirm immutable ECR image digest is deployed (never :latest)",
            "Await aws ecs wait services-stable and verify CloudWatch rollout alarms are OK",
        ],
        summary=(
            f"{'CodeDeploy Blue/Green' if is_bg else 'ECS Deployment Controller'} with "
            "immutable SHA/digest versioning, concurrency lock, and live CloudWatch alarm rollback."
        ),
    )


def _build_architecture(
    report: AnalysisReport,
    *,
    source_analysis_id: UUID,
    region: str = "us-east-1",
    workload_profile: WorkloadProfile | None = None,
    llm: LLMGateway | None = None,
    grounded: bool = False,
    hosting_mode: Literal["auto", "single_server_nginx"] = "auto",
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

    if not grounded and workload_profile is None and hosting_mode == "auto" and prices is not None:
        from cloudpilot_ai.architecture import container_postgres

        elig = container_postgres.eligibility(report)
        if elig.ok and elig.service is not None:
            plan = container_postgres.design(
                report,
                elig.service,
                source_analysis_id=source_analysis_id,
                prices=prices,
            )
            baseline_lines = [
                line.model_copy(update={"pricing_source": "fallback_baseline"})
                for line in plan.cost.lines
            ]
            return plan.model_copy(
                update={"cost": plan.cost.model_copy(update={"lines": baseline_lines})}
            )

    method: str = report.recommendation.method if report.recommendation else "container"
    if hosting_mode == "single_server_nginx":
        method = "single_server_nginx"
    elif workload_profile is not None and method != "static_site":
        method = "serverless" if workload_profile.expected_users < 1000 else "container"
    used_ids: set[str] = set()
    components: list[Component] = []
    services: list[DetectedService] = []
    http_services: list[DetectedService] = []
    service_comp_ids: dict[str, str] = {}
    nginx_id: str | None = None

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
                    config={
                        "origin_access_control": True,
                        "https_only": True,
                        "origin_type": "s3",
                        "default_ttl_sec": 86400,
                    },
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
        tokens = _stack_tokens(report)
        has_cache = any(d.engine in {"redis", "memcached"} for d in report.data_stores)
        has_rds_store = any(
            d.engine in {"postgresql", "mysql", "mariadb"} for d in report.data_stores
        )
        has_sqlite = any(d.engine == "sqlite" for d in report.data_stores)
        has_object_store = any(d.engine in {"s3", "minio"} for d in report.data_stores) or any(
            sig in tok for sig in _UPLOAD_STORAGE_SIGNALS for tok in tokens
        )
        has_shared_fs = any(sig in tok for sig in _SHARED_FS_SIGNALS for tok in tokens)
        rds_iops = 3000 if wp_storage_gb < 400 else 6000
        rds_tput = 125 if wp_storage_gb < 400 else 250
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
                                "storage_type": "gp3",
                                "iops": rds_iops,
                                "throughput_mbps": rds_tput,
                                "storage_encrypted": True,
                                "multi_az": wp_multi_az or wp_users > 50_000,
                                "read_replica": wp_read_replica,
                            },
                            rationale=f"Managed Amazon RDS ({ds.engine}) in private subnets.",
                        )
                    )
                    db_deps.append(ds_id)
            elif ds.engine in {"redis", "memcached"}:
                cache_id = _slug(f"cache-{ds.engine}", used_ids)
                cache_cfg = _elasticache_config(
                    ds.engine,
                    wp_users=wp_users,
                    wp_multi_az=wp_multi_az,
                )
                components.append(
                    Component(
                        id=cache_id,
                        type=ComponentType.ELASTICACHE,
                        depends_on=[vpc_id],
                        config=cache_cfg,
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

        if (
            method == "container"
            and not has_cache
            and workload_profile is not None
            and (wp_users > 50_000 or (has_rds_store and (wp_users >= 10_000 or wp_ratio >= 4.0)))
        ):
            cache_id = _slug("cache-redis", used_ids)
            cache_cfg = _elasticache_config(
                "redis",
                wp_users=wp_users,
                wp_multi_az=wp_multi_az,
            )
            components.append(
                Component(
                    id=cache_id,
                    type=ComponentType.ELASTICACHE,
                    depends_on=[vpc_id],
                    config=cache_cfg,
                    rationale=(
                        f"Added ElastiCache Redis ({cache_cfg['node_type']}, "
                        f"multi_az={cache_cfg['multi_az']}) to offload DB reads and share sessions "
                        f"at {wp_users:,} users / {wp_ratio}x peak."
                    ),
                )
            )
            db_deps.append(cache_id)

        if has_object_store and not any(c.type == ComponentType.S3 for c in components):
            s3_up_id = _slug("uploads-bucket", used_ids)
            components.append(
                Component(
                    id=s3_up_id,
                    type=ComponentType.S3,
                    config={
                        "versioning": True,
                        "public_access_block": True,
                        "encryption": "SSE-S3",
                        "storage_gb": max(20, int(wp_storage_gb)),
                    },
                    rationale=(
                        "Private encrypted Amazon S3 bucket for durable user uploads and media, "
                        "preventing local disk writes on compute instances."
                    ),
                )
            )
            db_deps.append(s3_up_id)

        if method == "container" and has_shared_fs:
            efs_id = _slug("shared-efs", used_ids)
            components.append(
                Component(
                    id=efs_id,
                    type=ComponentType.EFS,
                    depends_on=[vpc_id],
                    config={
                        "encrypted": True,
                        "performance_mode": "generalPurpose",
                        "throughput_mode": "bursting",
                        "storage_gb": max(20, int(wp_storage_gb)),
                    },
                    rationale=(
                        "Encrypted Amazon EFS shared POSIX filesystem across Availability Zones "
                        "for workloads requiring shared read/write directories."
                    ),
                )
            )
            db_deps.append(efs_id)

        services = list(report.services) or [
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
        if hosting_mode == "single_server_nginx":
            nginx_id = _slug("nginx", used_ids)
            components.append(
                Component(
                    id=nginx_id,
                    type=ComponentType.NGINX,
                    depends_on=[vpc_id],
                    config={
                        "listen_ports": ["80", "443"],
                        "tls_termination": "lets_encrypt_certbot",
                        "reload_cmd": "nginx -t && nginx -s reload",
                    },
                    rationale=(
                        "Nginx reverse proxy terminating HTTPS on ports 80/443, serving static "
                        "assets, and routing traffic to local blue/green app upstream slots."
                    ),
                )
            )
            public_endpoints = [f"{nginx_id}:443", f"{nginx_id}:80"]
        elif http_services and method != "serverless":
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
                        "deregistration_delay_sec": 30,
                    },
                    rationale=(
                        "Application Load Balancer terminating public HTTP traffic with "
                        + (
                            f"path-based routing across {len(http_services)} HTTP services."
                            if len(http_services) > 1
                            else "health-checked target draining for zero-downtime rollouts."
                        )
                    ),
                )
            )
            public_endpoints = [f"{alb_id}:80"]
            if (
                method == "container"
                and workload_profile is not None
                and wp_users >= 10_000
                and any(s.service_type == ServiceType.WEB for s in http_services)
            ):
                cf_id = _slug("cdn", used_ids)
                components.append(
                    Component(
                        id=cf_id,
                        type=ComponentType.CLOUDFRONT,
                        depends_on=[alb_id],
                        config={
                            "origin_type": "alb",
                            "https_only": True,
                            "default_ttl_sec": 300,
                            "egress_gb": max(10, int(wp_users * 0.002)),
                        },
                        rationale=(
                            "Amazon CloudFront CDN in front of the ALB to cache static web assets "
                            "and cacheable HTTP responses at edge locations."
                        ),
                    )
                )
                public_endpoints.append(f"{cf_id}:HTTPS")
        else:
            public_endpoints = []

        ec2_itype, ec2_mem_mib, ec2_root_gb = _select_ec2_sizing(services, report)
        fargate_eph_gb = _select_fargate_ephemeral_gb(report)
        for svc in services:
            svc_id = _slug(svc.name, used_ids)
            service_comp_ids[svc.name] = svc_id
            if hosting_mode == "single_server_nginx":
                deps = [vpc_id, secrets_id, logs_id, *db_deps]
                if nginx_id is not None and svc in http_services:
                    deps.append(nginx_id)
                components.append(
                    Component(
                        id=svc_id,
                        type=ComponentType.EC2,
                        serves_service=svc.name,
                        depends_on=deps,
                        config={
                            "instance_type": ec2_itype,
                            "memory_mib": ec2_mem_mib,
                            "root_volume_type": "gp3",
                            "root_volume_size_gb": ec2_root_gb,
                            "root_volume_iops": 3000,
                            "root_volume_throughput_mbps": 125,
                            "root_volume_encrypted": True,
                            "port": svc.port or 8000,
                            "standby_port": (svc.port or 8000) + 1,
                            "bind_address": "127.0.0.1",
                            "desired_count": 1,
                        },
                        rationale=(
                            f"EC2 server ({ec2_itype}, {ec2_mem_mib} MiB RAM, {ec2_root_gb} GB "
                            f"gp3 EBS) hosting {svc.name} ({svc.language or 'app'}) on localhost "
                            f"ports {svc.port or 8000}/{(svc.port or 8000) + 1} behind Nginx."
                        ),
                    )
                )
            elif method == "serverless":
                monthly_reqs = (
                    workload_profile.expected_users
                    * workload_profile.avg_requests_per_user_per_day
                    * 30
                    if workload_profile
                    else 1_000_000
                )
                lambda_mem_mb = _select_lambda_memory_mb(svc, report)
                components.append(
                    Component(
                        id=svc_id,
                        type=ComponentType.LAMBDA,
                        serves_service=svc.name,
                        depends_on=[vpc_id, secrets_id, logs_id, *db_deps],
                        config={
                            "runtime": svc.language or "python3.12",
                            "memory_mb": lambda_mem_mb,
                            "monthly_requests": monthly_reqs,
                        },
                        rationale=(
                            f"AWS Lambda function ({lambda_mem_mb} MiB RAM) running serverless "
                            f"handler for {svc.name}."
                        ),
                    )
                )
            else:
                ecr_id = _slug(f"ecr-{svc.name}", used_ids)
                components.append(
                    Component(
                        id=ecr_id,
                        type=ComponentType.ECR,
                        config={
                            "scan_on_push": True,
                            **({} if grounded else {"image_tag_mutability": "IMMUTABLE"}),
                        },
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
                            "ephemeral_storage_gb": fargate_eph_gb,
                            "desired_count": min_cap,
                            "min_capacity": min_cap,
                            "max_capacity": max_cap,
                            "az_spread": 2,
                            "deployment_minimum_healthy_percent": 100,
                            "deployment_maximum_percent": 200,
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
    if method != "static_site" and has_sqlite:
        risks.append(
            Finding(
                code="LOCAL_DISK_SQLITE",
                severity=Severity.WARNING,
                message=(
                    "SQLite writes to local disk, risking data loss on container restarts and "
                    "split-brain across multiple instances."
                ),
                suggested_action="Migrate to managed Amazon RDS PostgreSQL in private subnets.",
            )
        )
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

    topology, deployment_safety = _build_topology_and_safety(
        method=method,
        hosting_mode=hosting_mode,
        components=components,
        services=services,
        service_comp_ids=service_comp_ids,
        http_services=http_services,
        workload_profile=workload_profile,
        nginx_id=nginx_id,
    )

    caching_design = _build_caching_design(
        method=method,
        components=components,
        report=report,
        workload_profile=workload_profile,
    )
    storage_and_memory = _build_storage_and_memory(
        method=method,
        hosting_mode=hosting_mode,
        components=components,
        report=report,
        topology=topology,
    )
    deployment_manager = _build_deployment_manager(
        method=method,
        hosting_mode=hosting_mode,
        components=components,
        deployment_safety=deployment_safety,
    )

    return ArchitecturePlan(
        schema_version="1.2",
        source_analysis_id=source_analysis_id,
        archetype=None,
        automated=not region_fallback,
        region=eff_region,
        workload_profile=workload_profile,
        components=components,
        topology=topology,
        deployment_safety=deployment_safety,
        caching=caching_design,
        storage_and_memory=storage_and_memory,
        deployment_manager=deployment_manager,
        assumptions=assumptions,
        security=SecurityDesign(
            network_isolation=(
                "Only Nginx ports 80/443 exposed publicly; app binds to 127.0.0.1 and "
                "data tier sits in private subnets."
                if hosting_mode == "single_server_nginx"
                else "Public ingress restricted to ALB/CloudFront; data tier in private subnets."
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
    if plan.topology is not None:
        lines.append(
            f"Topology ({plan.topology.pattern.value}, multi_service={plan.topology.multi_service},"
            f" multi_server={plan.topology.multi_server}): {plan.topology.summary}"[:400]
        )
    if plan.deployment_safety is not None:
        ds = plan.deployment_safety
        lines.append(
            f"Rollout: strategy={ds.rollout_strategy.value}, "
            f"zero_downtime={ds.zero_downtime_capable}, "
            f"min_healthy={ds.minimum_healthy_percent}%, max={ds.maximum_percent}%, "
            f"drain={ds.deregistration_delay_sec}s, rollback={ds.rollback.mechanism}"
        )
    if plan.caching is not None:
        c_desc = (
            ", ".join(f"{layer.component_id}:{layer.engine}" for layer in plan.caching.layers)
            or "none"
        )
        lines.append(
            f"Caching: enabled={plan.caching.enabled}, layers=[{c_desc}], "
            f"invalidation={plan.caching.invalidation_strategy}"
        )
    if plan.storage_and_memory is not None:
        sm = plan.storage_and_memory
        lines.append(
            f"Storage & Memory: {len(sm.volumes)} volume(s), {len(sm.memory_profiles)} memory "
            f"profile(s), warnings={len(sm.local_disk_warnings)}"
        )
    if plan.deployment_manager is not None:
        dm = plan.deployment_manager
        lines.append(
            f"Deployment Manager: controller={dm.controller}, lock={dm.concurrency_lock}, "
            f"tagging={dm.versioning.artifact_tagging}, alarms={len(dm.rollout_alarms)}"
        )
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
    hosting_mode: Literal["auto", "single_server_nginx"] = "auto",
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
        hosting_mode=hosting_mode,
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
