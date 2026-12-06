"""Phase 2: General AWS Architecture Recommender built on existing contracts & price tables."""

from __future__ import annotations

import logging
import re
from uuid import UUID

from pydantic import Field

from cloudpilot_ai.architecture import container_postgres
from cloudpilot_ai.architecture.pricing import PriceTable, load_prices, monthly
from cloudpilot_ai.contracts import (
    AnalysisReport,
    ArchitecturePlan,
    Assumption,
    Component,
    ComponentType,
    CostEstimate,
    CostLine,
    DetectedService,
    Impact,
    SecurityDesign,
    ServiceType,
    Strict,
)
from cloudpilot_ai.ports import LLMGateway

# Fallback monthly USD rates ONLY for genuinely unpriced components (VPC is $0 by AWS design).
_FALLBACK_UNIT_PRICES: dict[ComponentType, tuple[float, str]] = {
    ComponentType.VPC: (0.0, "VPC, subnets, and route tables carry no base hourly charge"),
    ComponentType.OTHER: (7.59, "1 t4g.micro EC2/custom compute baseline x 730h (fallback)"),
}


class ArchitectureRefinement(Strict):
    """Optional LLM refinement output for rationales or missing non-secret config hints."""

    additional_assumptions: list[str] = Field(default_factory=list)
    rationale_overrides: dict[str, str] = Field(default_factory=dict)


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


def price_component(comp: Component, prices: PriceTable | None = None) -> CostLine:
    """Compute a deterministic monthly USD CostLine, flagging price_table vs fallback."""
    if prices is not None:
        items = prices.items
        if (
            comp.type == ComponentType.ECS_SERVICE
            and "fargate_vcpu_hour" in items
            and "fargate_gb_hour" in items
        ):
            vcpu = float(comp.config.get("cpu") or 256) / 1024.0
            mem_gb = float(comp.config.get("memory") or 512) / 1024.0
            count = float(comp.config.get("desired_count") or 1)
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
            if "aurora" in engine and "aurora_serverless_v2_acu_hour" in items:
                acus = float(comp.config.get("min_acu") or 0.5)
                usd = round(
                    monthly(prices["aurora_serverless_v2_acu_hour"], acus, hourly=True)
                    + monthly(prices["rds_gp3_gb_month"], 20, hourly=False),
                    2,
                )
                return CostLine(
                    component_id=comp.id,
                    monthly_usd=usd,
                    basis=f"Aurora Serverless v2 ({acus} ACU x 730h) + 20 GB storage",
                    pricing_source="price_table",
                )
            if "rds_postgres_t4g_micro_hour" in items and "rds_gp3_gb_month" in items:
                usd = round(
                    monthly(prices["rds_postgres_t4g_micro_hour"], 1, hourly=True)
                    + monthly(prices["rds_gp3_gb_month"], 20, hourly=False),
                    2,
                )
                return CostLine(
                    component_id=comp.id,
                    monthly_usd=usd,
                    basis=f"{engine} ({comp.config.get('instance_class', 'db.t4g.micro')}) + 20 GB",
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
            reqs = float(comp.config.get("monthly_millions") or 1.0) * 1_000_000
            gb_sec = float(comp.config.get("monthly_gb_seconds") or 400_000)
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
            gb = float(comp.config.get("storage_gb") or 20)
            usd = monthly(prices["s3_standard_gb_month"], gb, hourly=False)
            return CostLine(
                component_id=comp.id,
                monthly_usd=usd,
                basis=f"{int(gb)} GB S3 Standard storage",
                pricing_source="price_table",
            )
        if comp.type == ComponentType.CLOUDFRONT and "cloudfront_us_transfer_out_gb" in items:
            gb = float(comp.config.get("egress_gb") or 10)
            usd = monthly(prices["cloudfront_us_transfer_out_gb"], gb, hourly=False)
            return CostLine(
                component_id=comp.id,
                monthly_usd=usd,
                basis=f"{int(gb)} GB CloudFront US data transfer out",
                pricing_source="price_table",
            )
        if comp.type == ComponentType.ECR and "ecr_storage_gb_month" in items:
            gb = float(comp.config.get("storage_gb") or 10)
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

    base_usd, basis = _FALLBACK_UNIT_PRICES.get(
        comp.type, (0.0, "Unpriced custom AWS resource (fallback)")
    )
    return CostLine(
        component_id=comp.id,
        monthly_usd=base_usd,
        basis=basis,
        pricing_source="fallback",
    )


def recompute_cost(
    components: list[Component],
    *,
    pricing_as_of: str,
    region: str = "us-east-1",
    confidence: float = 0.75,
) -> CostEstimate:
    """Recompute CostEstimate from components so monthly_total always equals sum(lines)."""
    try:
        prices = load_prices(region)
        as_of = prices.pricing_as_of
    except LookupError:
        prices = None
        as_of = pricing_as_of

    lines = [price_component(c, prices) for c in components]
    total = round(sum(line.monthly_usd for line in lines), 2)
    return CostEstimate(
        currency="USD",
        monthly_total=total,
        lines=lines,
        pricing_as_of=as_of,
        confidence=confidence,
    )


def recommend_architecture(
    report: AnalysisReport,
    *,
    source_analysis_id: UUID,
    region: str = "us-east-1",
    llm: LLMGateway | None = None,
) -> ArchitecturePlan:
    """Phase 2: Convert any validated AnalysisReport into a machine-consumable ArchitecturePlan.

    Reuses the deterministic container-postgres archetype when eligible, and synthesizes a
    general AWS architecture for static sites, serverless functions, multi-service containers,
    and worker/queue stacks.
    """
    prices = load_prices(region)
    elig = container_postgres.eligibility(report)
    if elig.ok and elig.service is not None:
        return container_postgres.design(
            report,
            elig.service,
            source_analysis_id=source_analysis_id,
            prices=prices,
        )

    method = report.recommendation.method if report.recommendation else "container"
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

        # Data stores & queues from AnalysisReport
        db_deps: list[str] = []
        for ds in report.data_stores:
            if ds.engine in {"postgresql", "mysql", "mariadb"}:
                ds_id = _slug(f"db-{ds.engine}", used_ids)
                components.append(
                    Component(
                        id=ds_id,
                        type=ComponentType.RDS,
                        depends_on=[vpc_id],
                        config={"engine": ds.engine, "instance_class": "db.t4g.micro"},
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
                components.append(
                    Component(
                        id=svc_id,
                        type=ComponentType.LAMBDA,
                        serves_service=svc.name,
                        depends_on=[vpc_id, secrets_id, logs_id, *db_deps],
                        config={"runtime": svc.language or "python3.12", "memory_mb": 512},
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
                components.append(
                    Component(
                        id=svc_id,
                        type=ComponentType.ECS_SERVICE,
                        serves_service=svc.name,
                        depends_on=deps,
                        config={
                            "port": svc.port or 8000,
                            "cpu": 256,
                            "memory": 512,
                            "desired_count": 1,
                        },
                        rationale=(
                            f"ECS Fargate service running {svc.name} "
                            f"({svc.language or 'container'})."
                        ),
                    )
                )

    assumptions = [
        Assumption(
            statement="Baseline sizing assumes 1 task/node and low-to-moderate steady traffic.",
            impact=Impact.MEDIUM,
        )
    ]

    if llm is not None and llm.available:
        try:
            comp_summary = ", ".join(f"{c.id}:{c.type.value}" for c in components)
            resp = llm.complete_structured(
                system=(
                    "You are an AWS Solutions Architect. Provide concise architecture assumptions "
                    "for the recommended components."
                ),
                user=(
                    f"Repository summary: {report.summary}\n"
                    f"Components: {comp_summary}\n"
                    "Return ArchitectureRefinement JSON."
                ),
                schema=ArchitectureRefinement,
            )
            if isinstance(resp.data, ArchitectureRefinement):
                for stmt in resp.data.additional_assumptions[:3]:
                    if stmt.strip():
                        assumptions.append(Assumption(statement=stmt[:450], impact=Impact.LOW))
        except Exception as exc:
            logging.getLogger(__name__).warning("LLM arch refinement skipped: %s", exc)

    cost = recompute_cost(
        components,
        pricing_as_of=prices.pricing_as_of,
        region=region,
        confidence=min(0.85, max(0.5, report.overall_confidence)),
    )

    return ArchitecturePlan(
        schema_version="1.1",
        source_analysis_id=source_analysis_id,
        archetype=None,
        automated=True,
        region=region,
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
        risks=list(report.warnings),
        requires_human_approval=True,
    )
