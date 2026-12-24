"""Archetype "web-app": the static files, services and workers of one repository behind one
CloudFront address, with or without a managed PostgreSQL or MySQL database and a cache.

Deterministic: the same report always gives the same plan. The proposal uses the smallest preset;
the environment's own settings decide the final size, and every deployment shows its real plan and
price before anyone approves it."""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from uuid import UUID

from cloudpilot_ai.architecture import many
from cloudpilot_ai.architecture.presets import (
    ENGINE_VERSIONS,
    MOST_ADDRESSES,
    PRESETS,
    Shape,
    estimate,
    total,
)
from cloudpilot_ai.architecture.pricing import PriceTable
from cloudpilot_ai.automation import MANAGED_CACHES, MANAGED_DATABASES, WEB_APP, not_automated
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
    Topology,
    Workload,
    WorkloadProfile,
)
from cloudpilot_ai.words import counted

HTTP_TYPES = {ServiceType.API, ServiceType.WEB}
# Variables the deployment provides itself.
DATABASE_ENV = ("DATABASE_URL", "DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD")
CACHE_ENV = ("REDIS_URL", "REDIS_HOST", "REDIS_PORT")
MAX_SERVICES = 10
FRONT_NAMES = {"web", "www", "frontend", "front", "client", "ui", "app", "site"}


@dataclass(frozen=True)
class Container:
    service: DetectedService
    name: str  # in AWS and in the plan: 2 to 20 lower-case letters, digits and dashes
    image_of: DetectedService  # itself, or the service in whose image this worker runs
    path: str | None = None  # what visitors ask for; None: a worker
    strip_path: bool = False  # the service does not know the path it is published under
    workload: Workload | None = None  # of an application of many containers

    @property
    def runs_once(self) -> bool:
        return self.workload is not None and self.workload.role == "job"

    @property
    def alone(self) -> bool:
        """One copy, however large the environment is: a second one would do everything twice."""
        if self.workload is not None:
            return self.workload.role != "service" or self.workload.engine is not None
        return self.path is None

    @property
    def command(self) -> str | None:
        """Overrides the image's own command, for a worker that shares an image."""
        shared = self.service.metadata.get("runs_in")
        return str(self.service.metadata["start_command"]) if shared else None


@dataclass
class Eligibility:
    containers: list[Container] = field(default_factory=list)
    site: DetectedService | None = None
    engine: str | None = None
    cache: bool = False
    reasons: list[str] = field(default_factory=list)
    topology: Topology | None = None

    @property
    def ok(self) -> bool:
        return bool(self.containers or self.site) and not self.reasons

    @property
    def service(self) -> DetectedService | None:
        """What answers the home page."""
        main = next((c.service for c in self.containers if c.path == "/"), None)
        return main or self.site

    @property
    def shape(self) -> Shape:
        return Shape(
            containers=tuple(c.name for c in self.containers),
            listening=any(c.path for c in self.containers),
            engine=self.engine,
            cache=self.cache,
            site=self.site is not None,
            single=frozenset(c.name for c in self.containers if c.alone),
            least={
                c.name: many.least_size(c.workload, c.service)
                for c in self.containers
                if c.workload is not None
            },
            done=frozenset(c.name for c in self.containers if c.runs_once),
            buckets=len(self.topology.buckets) if self.topology else 0,
            files=any(c.workload.volumes for c in self.containers if c.workload),
        )


def generated_for(report: AnalysisReport, service: DetectedService) -> GeneratedDockerfile | None:
    return next((d for d in report.dockerfiles if d.service == service.name), None)


def _is_site(report: AnalysisReport, service: DetectedService) -> bool:
    """Files without a server. A Dockerfile of the customer's own means they want a container."""
    image = generated_for(report, service)
    return not service.has_dockerfile and image is not None and image.provider == "static"


def _names(services: list[DetectedService]) -> dict[str, str]:
    taken = {"vpc", "cdn", "balancer", "db", "cache", "secrets", "logs", "registry", "site"}
    names = {}
    for service in services:
        base = re.sub(r"[^a-z0-9]+", "-", service.name.lower()).strip("-")
        base = base if re.match(r"[a-z]", base) and base not in taken else f"app-{base}".strip("-")
        base = base[:20].strip("-") if len(base) > 1 else f"app-{base}"
        name, number = base, 2
        while name in taken:
            name = f"{base[:17].strip('-')}-{number}"
            number += 1
        taken.add(name)
        names[service.name] = name
    return names


def _front(services: list[DetectedService]) -> DetectedService:
    """The service people see first."""

    def rank(service: DetectedService) -> tuple[bool, bool, bool, str]:
        return (
            service.service_type is not ServiceType.WEB,
            service.name.lower() not in FRONT_NAMES,
            service.path not in {".", ""},
            service.name,
        )

    return min(services, key=rank)


def _paths(
    http: list[DetectedService], names: dict[str, str], site: DetectedService | None
) -> dict[str, tuple[str, bool]]:
    """Path of each service, and whether to remove it before the service sees the request."""
    front = None if site is not None or not http else _front(http)
    paths = {} if front is None else {front.name: ("/", False)}
    others = [s for s in http if s is not front]
    for service in others:
        knows_api = bool(service.metadata.get("serves_api_path"))
        path = "/api" if knows_api or len(others) == 1 else f"/{names[service.name]}"
        if path in {p for p, _ in paths.values()}:
            path, knows_api = f"/{names[service.name]}", False
        paths[service.name] = (path, not (knows_api and path == "/api"))
    return paths


def _many(report: AnalysisReport, topology: Topology, fit: Eligibility) -> Eligibility:
    """An application of many containers, as its analysis describes it."""
    if len(topology.workloads) > many.MAX_CONTAINERS:
        fit.reasons.append(f"it has more than {many.MAX_CONTAINERS} containers")
    fit.topology = topology
    fit.engine = MANAGED_DATABASES[topology.database] if topology.database else None
    fit.cache = topology.cache
    front = many.front_of(topology)
    if front is None:
        fit.reasons.append("no container answers visitors")
    places = many.placed(topology)
    services = {p.name: many.service_of(report, p.workload) for p in places}
    for place in places:
        w = place.workload
        if w.public and not w.ports:
            fit.reasons.append(f"the port of {w.name} is unknown")
        path = "/" if w is front else f"/{place.name}" if w.public else None
        fit.containers.append(
            Container(services[place.name], place.name, services[place.image_of], path, workload=w)
        )
    return fit


def eligibility(report: AnalysisReport) -> Eligibility:
    """Why this report does (not) fit the archetype. Reasons are shown to the user."""
    fit = Eligibility()
    if report.blockers:
        fit.reasons.append(f"the analysis has {counted(len(report.blockers), 'blocker')}")
    if report.topology is not None:
        return _many(report, report.topology, fit)
    method = report.recommendation.method if report.recommendation else None
    if method not in (None, "container", "static_site"):
        fit.reasons.append(f"the recommended deployment is {method}")
    sites = [s for s in report.services if _is_site(report, s)]
    http = [s for s in report.services if s.service_type in HTTP_TYPES and s not in sites]
    workers = [s for s in report.services if s.service_type is ServiceType.WORKER]
    unclear = [s.name for s in report.services if s not in [*sites, *http, *workers]]
    if method == "static_site" and not sites:
        fit.reasons.append("it is a static site and CloudPilot does not know how to build it")
    if len(sites) > 1:
        fit.reasons.append(f"it has {len(sites)} static sites and one address")
    if not sites and not http:
        fit.reasons.append("no service answers HTTP")
    if unclear:
        fit.reasons.append(f"it is not clear what {', '.join(unclear[:5])} does")
    if len(http) + len(workers) > MAX_SERVICES:
        fit.reasons.append(f"it has more than {MAX_SERVICES} services")
    by_name = {s.name: s for s in report.services}
    names, paths = _names([*http, *workers]), {}
    fit.site = sites[0] if len(sites) == 1 else None
    paths = _paths(http, names, fit.site)
    for service in [*http, *workers]:
        image_of = by_name.get(str(service.metadata.get("runs_in")), service)
        if not image_of.has_dockerfile and generated_for(report, image_of) is None:
            fit.reasons.append(f"service {service.name} has no Dockerfile")
        if service in http and service.port is None:
            fit.reasons.append(f"the port of service {service.name} is unknown")
        path, strip = paths.get(service.name, (None, False))
        fit.containers.append(Container(service, names[service.name], image_of, path, strip))
    engines = {str(d.engine) for d in report.data_stores}
    managed = sorted(engines & MANAGED_DATABASES.keys())
    if len(managed) > 1:
        fit.reasons.append(f"it uses {' and '.join(managed)}; answer which one to create")
    if others := not_automated(engines):
        fit.reasons.append(f"other data stores are not automated yet: {', '.join(others)}")
    if fit.containers:
        fit.engine = MANAGED_DATABASES[managed[0]] if len(managed) == 1 else None
        fit.cache = bool(engines & MANAGED_CACHES)
    return fit


def _network_components(fit: Eligibility) -> list[Component]:
    parts = [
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
        )
    ]
    if not fit.containers:
        return parts
    many = sum(not c.runs_once for c in fit.containers) > MOST_ADDRESSES
    parts.insert(
        0,
        Component(
            id="vpc",
            type=ComponentType.VPC,
            config={
                "cidr": "10.42.0.0/16",
                "availability_zones": 2,
                "public_subnets": 2,
                "private_subnets": 2,
                "nat_gateway": many,
            },
            rationale=(
                "A private network across two Availability Zones. Nothing in it accepts "
                "connections from the internet; "
                + (
                    "so many containers leave through one NAT gateway, which costs less than an "
                    "address for each."
                    if many
                    else "no NAT gateway, which would cost more than the application."
                )
            ),
        ),
    )
    listening = [c for c in fit.containers if c.path]
    if listening:
        health = listening[0].service.health_endpoint or "/"
        checks = f"checks {health}" if len(listening) == 1 else "checks each service"
        parts.append(
            Component(
                id="balancer",
                type=ComponentType.NLB,
                depends_on=["cdn", "vpc"],
                config={"scheme": "internal", "health_check_path": health},
                rationale=(
                    f"An internal load balancer that only CloudFront and your own services can "
                    f"reach. It {checks} and sends traffic only to healthy tasks, so releases "
                    "replace tasks without downtime."
                ),
            )
        )
    return parts


def _data_components(fit: Eligibility) -> list[Component]:
    size, parts = PRESETS["development"], []
    if fit.engine:
        parts.append(
            Component(
                id="db",
                type=ComponentType.RDS,
                depends_on=["vpc"],
                config={
                    "engine": fit.engine,
                    "engine_version": ENGINE_VERSIONS[fit.engine],
                    "instance_class": size.database_class,
                    "storage_gb": size.storage_gb,
                    "multi_az": size.multi_az,
                    "publicly_accessible": False,
                    "storage_encrypted": True,
                    **({"databases": fit.topology.databases} if fit.topology else {}),
                },
                rationale=(
                    f"The analysis found {_ENGINE_LABEL[fit.engine]}, so CloudPilot creates a "
                    "managed database in the private subnets that only the application can reach."
                ),
            )
        )
    if fit.cache:
        parts.append(
            Component(
                id="cache",
                type=ComponentType.ELASTICACHE,
                depends_on=["vpc"],
                config={"engine": "valkey", "node_type": size.cache_node, "standby": False},
                rationale=(
                    "The analysis found Redis. Valkey is its open-source continuation: the same "
                    "clients and commands, for less money on AWS. Only the application reaches it."
                ),
            )
        )
    return parts


def _site_components(report: AnalysisReport, fit: Eligibility) -> list[Component]:
    if fit.site is None:
        return []
    return [
        Component(
            id="site",
            type=ComponentType.S3,
            serves_service=fit.site.name,
            depends_on=["cdn"],
            config={
                "service_path": fit.site.path,
                "built": bool(fit.site.metadata.get("needs_build")),
                "public_access_block": True,
            },
            rationale=(
                f"{fit.site.name} is files, not a server: a private bucket that only CloudFront "
                "reads. Every release has its own folder, so going back is instant."
            ),
        )
    ]


def _release_command(image: GeneratedDockerfile | None, service: DetectedService) -> str | None:
    """It comes with the Dockerfile that CloudPilot wrote, or from the analysis of the author's."""
    if image is not None:
        return image.release_command
    found = service.metadata.get("release_command")
    return str(found) if found else None


def _container_component(
    report: AnalysisReport, fit: Eligibility, container: Container, env_names: list[str]
) -> Component:
    size, service = PRESETS["development"], container.service
    image = generated_for(report, container.image_of)
    base = ["vpc", "secrets", "registry"]
    base += ["balancer"] if container.path else []
    base += (["db"] if fit.engine else []) + (["cache"] if fit.cache else [])
    config: dict[str, str | int | float | bool | list[str] | None] = {
        "launch_type": "FARGATE",
        "cpu": size.cpu,
        "memory": size.memory,
        "min_tasks": size.min_tasks,
        "max_tasks": size.max_tasks,
        "container_port": service.port if container.path else None,
        "health_path": (service.health_endpoint or "/") if container.path else None,
        # an API without a home page says 404 there and works all the same
        # and Django says 400 to the load balancer, which asks for an address and not for a name
        "health_known": service.health_endpoint is not None and service.framework != "Django"
        if container.path
        else None,
        "path": container.path,
        "strip_path": container.strip_path,
        "command": container.command,
        "image_of": container.image_of.name,
        "service_path": service.path,
        "env_names": env_names[:100],
        # a worker shares its image, and the release command runs once
        "release_command": _release_command(image, service)
        if container.service is container.image_of
        else None,
    }
    kind = service.framework or service.language or "container"
    where = (
        "answers every address"
        if container.path == "/"
        else f"answers {container.path}"
        if container.path
        else "works in the background and has no address"
    )
    return Component(
        id=container.name,
        type=ComponentType.ECS_SERVICE,
        serves_service=service.name,
        depends_on=base,
        config=config,
        rationale=(
            f"Service {service.name} ({kind}) {where}. It runs as a Fargate task: no servers to "
            + (
                "manage, and the number of tasks can follow the load."
                if container.path
                else "manage. One copy runs unless you choose more."
            )
        ),
    )


def _alone(component: Component) -> bool:
    role = component.config.get("role")
    if role is None:  # plans from before several services had no path either
        return component.config.get("path", "/") is None
    return role != "service"


def shape_of(components: Sequence[Component]) -> Shape:
    """What a design runs, after somebody may have edited it."""
    services = [c for c in components if c.type is ComponentType.ECS_SERVICE]
    background = frozenset(c.id for c in services if _alone(c))
    listening = any(c.config.get("path", "/") is not None for c in services)
    database = next((c for c in components if c.type is ComponentType.RDS), None)
    kinds = {c.type for c in components}
    return Shape(
        containers=tuple(c.id for c in services),
        listening=listening,
        engine=str(database.config["engine"]) if database else None,
        cache=ComponentType.ELASTICACHE in kinds,
        site=ComponentType.S3 in kinds,
        single=background,
        least={
            c.id: (int(str(c.config["cpu"])), int(str(c.config["memory"])))
            for c in services
            if c.config.get("role")
        },
        done=frozenset(c.id for c in services if c.config.get("role") == "job"),
        buckets=sum(c.type is ComponentType.BUCKET for c in components),
        files=ComponentType.EFS in kinds,
    )


# lines of the estimate that belong to a component with another name
_PRICED_AT = {
    "network": ComponentType.VPC,
    "balancer": ComponentType.NLB,
    "cdn": ComponentType.CLOUDFRONT,
    "site": ComponentType.S3,
    "logs": ComponentType.CLOUDWATCH,
    "registry": ComponentType.ECR,
    "database": ComponentType.RDS,
    "cache": ComponentType.ELASTICACHE,
    "secrets": ComponentType.SECRETS_MANAGER,
    "files": ComponentType.BUCKET,
    "folders": ComponentType.EFS,
}


def cost_lines(components: Sequence[Component], prices: PriceTable) -> list[CostLine]:
    """Price of the smallest size, line by line, at the component each line belongs to."""
    ids = {c.type: c.id for c in components}
    return [
        CostLine(
            component_id=ids.get(_PRICED_AT[line.part], line.part)
            if line.part in _PRICED_AT
            else line.part,
            monthly_usd=line.monthly_usd,
            basis=line.basis,
        )
        for line in estimate(PRESETS["development"], shape_of(components), prices)
    ]


def _containers(report: AnalysisReport, fit: Eligibility, env_names: list[str]) -> list[Component]:
    if fit.topology is None:
        return [_container_component(report, fit, c, env_names) for c in fit.containers]
    front, names = many.front_of(fit.topology), many.names_of(fit.topology)
    setup = many.database_setup(fit.topology, fit.engine) if fit.engine else None
    found = [
        many.container(
            report,
            fit.topology,
            place,
            names,
            front.name if front else None,
            _release_command(None, many.service_of(report, place.workload)),
        )
        for place in many.placed(fit.topology)
    ]
    return [setup, *found] if setup else found


def design(
    report: AnalysisReport, fit: Eligibility, *, source_analysis_id: UUID, prices: PriceTable
) -> ArchitecturePlan:
    service = fit.service
    assert service is not None  # noqa: S101 - eligibility() guarantees it
    provided = {"PORT", "APP_URL"}
    provided |= set(DATABASE_ENV if fit.engine else ()) | set(CACHE_ENV if fit.cache else ())
    env_names = sorted({e.name for e in report.env_vars if e.name not in provided and e.required})
    components = [*_network_components(fit), *_data_components(fit)]
    if fit.topology is not None:
        components += many.shared_parts(fit.topology)
    if fit.containers:
        components.append(
            Component(
                id="secrets",
                type=ComponentType.SECRETS_MANAGER,
                depends_on=["db"] if fit.engine else [],
                config={
                    "holds": "the environment's secret variables",
                    "generated": bool(fit.engine),
                    **({"random": fit.topology.generated} if fit.topology else {}),
                },
                rationale=(
                    "Secret variables stay in your account and reach the application as "
                    "environment variables. CloudPilot stores their names, never their values."
                ),
            )
        )
        own = bool(fit.topology) or all(c.image_of.has_dockerfile for c in fit.containers)
        components.append(
            Component(
                id="registry",
                type=ComponentType.ECR,
                config={"dockerfile": "repository" if own else "generated"},
                rationale=(
                    "Each image is built in your account from the exact commit and kept in your "
                    "registry; the same image moves from one environment to the next."
                ),
            )
        )
    components += _site_components(report, fit)
    components += _containers(report, fit, env_names)
    if fit.containers:
        days = PRESETS["development"].log_days
        components.append(
            Component(
                id="logs",
                type=ComponentType.CLOUDWATCH,
                depends_on=[c.name for c in fit.containers],
                config={"log_group_retention_days": days},
                rationale=f"Output of every service, kept for {days} days.",
            )
        )

    lines = cost_lines(components, prices)
    by_preset = ", ".join(
        f"{name} ${total(estimate(preset, fit.shape, prices)):.0f}"
        for name, preset in PRESETS.items()
    )
    return ArchitecturePlan(
        source_analysis_id=source_analysis_id,
        region=prices.region,
        archetype=WEB_APP,
        automated=True,
        components=components,
        assumptions=_assumptions(fit, by_preset, env_names),
        security=_security(fit),
        cost=CostEstimate(
            monthly_total=round(sum(line.monthly_usd for line in lines), 2),
            lines=lines,
            pricing_as_of=prices.pricing_as_of,
            confidence=0.8,
        ),
        risks=_risks(report, fit),
    )


def _security(fit: Eligibility) -> SecurityDesign:
    if not fit.containers:
        return SecurityDesign(
            network_isolation="The bucket is private; only CloudFront can read the files.",
            encryption_at_rest=True,
            encryption_in_transit=True,
            secrets_strategy="A static site has no secrets: everything in it is public.",
            least_privilege_notes="CloudFront may read this account's sites and nothing else.",
            public_endpoints=["CloudFront HTTPS :443"],
        )
    return SecurityDesign(
        network_isolation=(
            "Only CloudFront and the application's own services reach the load balancer, only the "
            "load balancer reaches the application, and only the application reaches its data."
        ),
        encryption_at_rest=True,
        encryption_in_transit=True,
        secrets_strategy=(
            "AWS Secrets Manager in your account, injected when a task starts and pinned to "
            "one version per release; never stored by CloudPilot."
        ),
        least_privilege_notes=(
            "The execution role may pull the images, write the log group and read only this "
            "environment's secrets. The application's own role can do nothing by default."
        ),
        public_endpoints=["CloudFront HTTPS :443"],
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


def _assumptions(fit: Eligibility, by_preset: str, env_names: list[str]) -> list[Assumption]:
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
    ]
    if fit.topology is not None:
        return [*items, *many.assumptions(fit.topology)]
    shared = len(fit.containers) + (fit.site is not None) > 1
    for container in fit.containers:
        service = container.service
        if container.path and shared and container.path != "/":
            removed = "without that part" if container.strip_path else "unchanged"
            items.append(
                Assumption(
                    statement=(
                        f"{service.name} answers {container.path} and everything below it, and "
                        f"receives the path {removed}. Change either in the design."
                    ),
                    impact=Impact.HIGH,
                )
            )
        if container.path:
            who = f"{service.name} is" if shared else "the service is"
            items.append(
                Assumption(
                    statement=f"{service.health_endpoint} answers 2xx or 3xx when {who} healthy."
                    if service.health_endpoint
                    else f"No health route was detected: {who} healthy when / answers anything but "
                    "an error of the server (5xx).",
                    impact=Impact.MEDIUM if service.health_endpoint else Impact.HIGH,
                )
            )
    if len(fit.containers) > 1:
        example = next(c for c in fit.containers if c.path).name.upper().replace("-", "_")
        items.append(
            Assumption(
                statement=(
                    "All services share the environment's variables, and each finds the others by "
                    f"variables such as {example}_URL."
                ),
                impact=Impact.MEDIUM,
            )
        )
    if fit.engine:
        items.append(
            Assumption(
                statement=(
                    "The application reads its database from DATABASE_URL, or from DB_HOST, "
                    "DB_PORT, DB_NAME, DB_USER and DB_PASSWORD."
                ),
                impact=Impact.HIGH,
            )
        )
    if fit.cache:
        items.append(
            Assumption(
                statement="The application reads its cache from REDIS_URL, or from REDIS_HOST and "
                "REDIS_PORT.",
                impact=Impact.HIGH,
            )
        )
    if env_names:
        items.append(
            Assumption(
                statement=(
                    f"The code reads {counted(len(env_names), 'variable')} that you set, "
                    f"for example {', '.join(env_names[:5])}."
                ),
                impact=Impact.MEDIUM,
            )
        )
    return items


def _risks(report: AnalysisReport, fit: Eligibility) -> list[Finding]:
    risks = []
    if fit.containers:
        risks.append(
            Finding(
                code="SINGLE_TASK",
                severity=Severity.INFO,
                message="Development and staging run one task; production starts with two.",
                suggested_action="Choose the number of tasks in the environment's settings.",
            )
        )
    if fit.engine:
        risks.append(
            Finding(
                code="NO_DB_BACKUPS",
                severity=Severity.WARNING,
                message="Development databases have no backups and end with the environment.",
                suggested_action="Use the production size, or turn backups on, for real data.",
            )
        )
    if fit.cache:
        risks.append(
            Finding(
                code="CACHE_CAN_BE_LOST",
                severity=Severity.INFO,
                message="What is only in the cache can disappear when AWS replaces the node.",
                suggested_action="Keep data you need in the database; production has a standby.",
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
    if fit.topology is not None:
        risks += many.risks(fit.topology)
    for container in fit.containers:
        if container.path and container.service.health_endpoint is None:
            risks.append(
                Finding(
                    code="NO_HEALTH_ENDPOINT",
                    severity=Severity.WARNING,
                    message=(
                        f"No health route was found in {container.service.name}, so any answer of "
                        "/ below 500 counts as working."
                    ),
                    suggested_action="Add a light GET /health route.",
                )
            )
    return risks
