"""Archetype "web-app": one HTTP service on ECS Fargate behind CloudFront, with or without a
managed PostgreSQL or MySQL database.

Deterministic: the same report always gives the same plan. The proposal uses the smallest preset;
the environment's own settings decide the final size, and every deployment shows its real plan and
price before anyone approves it."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from uuid import UUID

from cloudpilot_ai.architecture.presets import ENGINE_VERSIONS, PRESETS, estimate, total
from cloudpilot_ai.architecture.pricing import PriceTable
from cloudpilot_ai.automation import MANAGED_DATABASES, WEB_APP, not_automated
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
    GeneratedDockerfile,
    Impact,
    SecurityDesign,
    ServiceType,
    Severity,
    WorkloadProfile,
)

HTTP_TYPES = {ServiceType.API, ServiceType.WEB}
# Variables the deployment provides itself.
DATABASE_ENV = ("DATABASE_URL", "DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD")


@dataclass(frozen=True)
class Eligibility:
    service: DetectedService | None
    engine: str | None
    reasons: list[str]

    @property
    def ok(self) -> bool:
        return self.service is not None and not self.reasons


def generated_for(report: AnalysisReport, service: DetectedService) -> GeneratedDockerfile | None:
    return next((d for d in report.dockerfiles if d.service == service.name), None)


def eligibility(report: AnalysisReport) -> Eligibility:
    """Why this report does (not) fit the archetype. Reasons are shown to the user."""
    reasons: list[str] = []
    if report.blockers:
        reasons.append(f"the analysis has {len(report.blockers)} blocker(s)")
    method = report.recommendation.method if report.recommendation else None
    if method not in (None, "container"):
        reasons.append(f"the recommended deployment is {method}, not a container")
    http = [s for s in report.services if s.service_type in HTTP_TYPES]
    if len(http) != 1:
        reasons.append(f"it needs exactly one HTTP service; found {len(http)}")
    service = http[0] if len(http) == 1 else None
    if service is not None:
        if not service.has_dockerfile and generated_for(report, service) is None:
            reasons.append(f"service {service.name} has no Dockerfile")
        if service.port is None:
            reasons.append(f"the port of service {service.name} is unknown")
    workers = [s.name for s in report.services if s.service_type is ServiceType.WORKER]
    if workers:
        reasons.append(f"background workers are not automated yet: {', '.join(workers[:5])}")
    engines = {str(d.engine) for d in report.data_stores}
    managed = sorted(engines & MANAGED_DATABASES.keys())
    if len(managed) > 1:
        reasons.append(f"it uses {' and '.join(managed)}; answer which one to create")
    others = not_automated(engines)
    if others:
        reasons.append(f"other data stores are not automated yet: {', '.join(others)}")
    engine = MANAGED_DATABASES[managed[0]] if len(managed) == 1 else None
    return Eligibility(service, engine, reasons)


_RESERVED_COMPONENT_IDS = frozenset({"vpc", "cdn", "balancer", "db", "secrets", "logs", "registry"})


def _slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9-]+", "-", name.lower()).strip("-")[:40] or "app"
    base = slug if slug[0].isalpha() else f"app-{slug}"[:40]
    if base in _RESERVED_COMPONENT_IDS:
        return f"svc-{base}"[:40]
    return base


def design(
    report: AnalysisReport, fit: Eligibility, *, source_analysis_id: UUID, prices: PriceTable
) -> ArchitecturePlan:
    service, engine = fit.service, fit.engine
    assert service is not None  # noqa: S101 - eligibility() guarantees it
    assert service.port is not None  # noqa: S101
    size = PRESETS["development"]
    app_id = _slug(service.name)
    health = service.health_endpoint or "/"
    image = generated_for(report, service)
    provided = {"PORT", *(DATABASE_ENV if engine else ())}
    env_names = sorted({e.name for e in report.env_vars if e.name not in provided and e.required})

    components = [
        Component(
            id="vpc",
            type=ComponentType.VPC,
            config={
                "cidr": "10.42.0.0/16",
                "availability_zones": 2,
                "public_subnets": 2,
                "private_subnets": 2,
                "nat_gateway": False,
            },
            rationale=(
                "A private network across two Availability Zones. Nothing in it accepts "
                "connections from the internet; no NAT gateway, which would cost more than the "
                "application."
            ),
        ),
        Component(
            id="cdn",
            type=ComponentType.CLOUDFRONT,
            config={
                "https": True,
                "custom_domain": "optional",
                "access": "public or a list of IPs",
            },
            rationale=(
                "CloudFront gives the application HTTPS on an address of its own from the first "
                "deployment, serves your domain when you add one, and is the only way in."
            ),
        ),
        Component(
            id="balancer",
            type=ComponentType.NLB,
            depends_on=["cdn", "vpc"],
            config={"scheme": "internal", "health_check_path": health},
            rationale=(
                f"An internal load balancer that only CloudFront can reach. It checks {health} "
                f"and sends traffic only to healthy tasks on port {service.port}, so releases "
                "replace tasks without downtime."
            ),
        ),
    ]
    if engine:
        components.append(
            Component(
                id="db",
                type=ComponentType.RDS,
                depends_on=["vpc"],
                config={
                    "engine": engine,
                    "engine_version": ENGINE_VERSIONS[engine],
                    "instance_class": size.database_class,
                    "storage_gb": size.storage_gb,
                    "multi_az": size.multi_az,
                    "publicly_accessible": False,
                    "storage_encrypted": True,
                },
                rationale=(
                    f"The analysis found {_ENGINE_LABEL[engine]}, so CloudPilot creates a managed "
                    "database in the private subnets that only the application can reach."
                ),
            )
        )
    components += [
        Component(
            id="secrets",
            type=ComponentType.SECRETS_MANAGER,
            depends_on=["db"] if engine else [],
            config={"holds": "the environment's secret variables", "generated": bool(engine)},
            rationale=(
                "Secret variables stay in your account and reach the application as environment "
                "variables. CloudPilot stores their names, never their values."
            ),
        ),
        Component(
            id="registry",
            type=ComponentType.ECR,
            config={"dockerfile": "repository" if service.has_dockerfile else "generated"},
            rationale=(
                "The image is built in your account from the exact commit and kept in your "
                "registry; the same image moves from one environment to the next."
            ),
        ),
        Component(
            id=app_id,
            type=ComponentType.ECS_SERVICE,
            serves_service=service.name,
            depends_on=["balancer", "vpc", "secrets", "registry", *(["db"] if engine else [])],
            config={
                "launch_type": "FARGATE",
                "cpu": size.cpu,
                "memory": size.memory,
                "min_tasks": size.min_tasks,
                "max_tasks": size.max_tasks,
                "container_port": service.port,
                "health_path": health,
                "release_command": image.release_command if image else None,
                "env_names": env_names[:100],
                "service_path": service.path,
            },
            rationale=(
                f"Service {service.name} ({service.framework or service.language or 'container'}) "
                f"runs as a Fargate task: no servers to manage, and the number of tasks can "
                "follow the load."
            ),
        ),
        Component(
            id="logs",
            type=ComponentType.CLOUDWATCH,
            depends_on=[app_id],
            config={"log_group_retention_days": size.log_days},
            rationale=f"Output of the application, kept for {size.log_days} days.",
        ),
    ]

    lines = estimate(size, engine, prices)
    at = {"service": app_id, "network": "vpc", "database": "db"}
    by_preset = ", ".join(
        f"{name} ${total(estimate(preset, engine, prices)):.0f}" for name, preset in PRESETS.items()
    )
    return ArchitecturePlan(
        source_analysis_id=source_analysis_id,
        region=prices.region,
        archetype=WEB_APP,
        automated=True,
        components=components,
        assumptions=_assumptions(service, engine, health, by_preset, env_names),
        security=SecurityDesign(
            network_isolation=(
                "Only CloudFront reaches the load balancer, only the load balancer reaches the "
                "application, and only the application reaches the database."
            ),
            encryption_at_rest=True,
            encryption_in_transit=True,
            secrets_strategy=(
                "AWS Secrets Manager in your account, injected when a task starts and pinned to "
                "one version per release; never stored by CloudPilot."
            ),
            least_privilege_notes=(
                "The execution role may pull the image, write its log group and read only this "
                "environment's secrets. The application's own role can do nothing by default."
            ),
            public_endpoints=["CloudFront HTTPS :443"],
        ),
        cost=CostEstimate(
            monthly_total=total(lines),
            lines=[
                CostLine(
                    component_id=at.get(line.part, line.part),
                    monthly_usd=line.monthly_usd,
                    basis=line.basis,
                )
                for line in lines
            ],
            pricing_as_of=prices.pricing_as_of,
            confidence=0.8,
        ),
        risks=_risks(report, service, engine),
    )


_ENGINE_LABEL = {"postgres": "PostgreSQL", "mysql": "MySQL"}


HEADROOM = 0.7  # plan for 70% of what a copy can do, so a peak has room


def with_workload(
    plan: ArchitecturePlan, profile: WorkloadProfile, requests_per_vcpu: float
) -> ArchitecturePlan:
    """Say what the expected load means for the sizes people choose per environment."""
    size = PRESETS["production"]
    daily = profile.expected_users * profile.avg_requests_per_user_per_day
    peak = daily / 86_400 * profile.peak_to_avg_ratio
    one_copy = size.cpu / 1024 * requests_per_vcpu * HEADROOM
    copies = max(size.min_tasks, math.ceil(peak / one_copy))
    enough = (
        f"the {size.min_tasks} copies production starts with are enough"
        if copies <= size.min_tasks
        else f"let production grow to {copies} copies or choose a larger processor"
    )
    note = Assumption(
        statement=(
            f"{profile.expected_users:,} users a day mean about {peak:.1f} requests per second at "
            f"the peak. One copy with {size.cpu / 1024:g} vCPU answers about {one_copy:.0f}, so "
            f"{enough}. This is an estimate: measure your application before you rely on it."
        ),
        impact=Impact.MEDIUM,
    )
    return plan.model_copy(
        update={"workload_profile": profile, "assumptions": [note, *plan.assumptions]}
    )


def _assumptions(
    service: DetectedService,
    engine: str | None,
    health: str,
    by_preset: str,
    env_names: list[str],
) -> list[Assumption]:
    found = "" if service.health_endpoint else " (no health route was detected)"
    items = [
        Assumption(
            statement=(
                f"Estimated monthly cost per environment size: {by_preset}. Every deployment "
                "shows the exact plan and price before you approve it."
            ),
            impact=Impact.MEDIUM,
        ),
        Assumption(
            statement="Prices assume 730 hours a month, on-demand rates and light traffic.",
            impact=Impact.LOW,
        ),
        Assumption(
            statement=f"{health} answers 2xx or 3xx when the service is healthy{found}.",
            impact=Impact.MEDIUM if service.health_endpoint else Impact.HIGH,
        ),
    ]
    if engine:
        items.append(
            Assumption(
                statement=(
                    "The application reads its database from DATABASE_URL, or from DB_HOST, "
                    "DB_PORT, DB_NAME, DB_USER and DB_PASSWORD."
                ),
                impact=Impact.HIGH,
            )
        )
    if env_names:
        items.append(
            Assumption(
                statement=(
                    f"The code reads {len(env_names)} variable(s) you set per environment, for "
                    f"example {', '.join(env_names[:5])}."
                ),
                impact=Impact.MEDIUM,
            )
        )
    return items


def _risks(report: AnalysisReport, service: DetectedService, engine: str | None) -> list[Finding]:
    risks = [
        Finding(
            code="SINGLE_TASK",
            severity=Severity.INFO,
            message="Development and staging run one task; production starts with two.",
            suggested_action="Choose the number of tasks in the environment's settings.",
        )
    ]
    if engine:
        risks.append(
            Finding(
                code="NO_DB_BACKUPS",
                severity=Severity.WARNING,
                message="Development databases have no backups and end with the environment.",
                suggested_action="Use the production size, or turn backups on, for real data.",
            )
        )
    if any(d.engine == "sqlite" for d in report.data_stores):
        risks.append(
            Finding(
                code="SQLITE_DATA_LOSS",
                severity=Severity.WARNING,
                message="The SQLite file is lost whenever a task is replaced.",
                suggested_action="Move to PostgreSQL before storing data you need.",
            )
        )
    if service.health_endpoint is None:
        risks.append(
            Finding(
                code="NO_HEALTH_ENDPOINT",
                severity=Severity.WARNING,
                message="No health route was found, so the home page decides whether a task works.",
                suggested_action="Add a light GET /health route.",
            )
        )
    return risks
