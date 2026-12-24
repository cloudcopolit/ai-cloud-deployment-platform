"""Facts -> AnalysisReport: resolve services, apply the user's answers, decide blockers and
missing information, and recommend a deployment method with its reasoning."""

from __future__ import annotations

import posixpath
import re
from collections import Counter
from collections.abc import Sequence
from typing import Literal

from cloudpilot_ai.analysis import platform
from cloudpilot_ai.analysis.candidate_selection import reportable_service_candidates
from cloudpilot_ai.analysis.dockerfiles import plan_dockerfiles
from cloudpilot_ai.analysis.facts import Facts, ServiceCandidate
from cloudpilot_ai.analysis.files import LANGUAGE_BY_EXT
from cloudpilot_ai.analysis.migrations import plan_migrations
from cloudpilot_ai.analysis.topology.build import is_platform
from cloudpilot_ai.automation import MANAGED_CACHES, MANAGED_DATABASES, not_automated
from cloudpilot_ai.contracts import (
    AnalysisMeta,
    AnalysisReport,
    DeploymentRecommendation,
    DetectedService,
    Framework,
    GeneratedDockerfile,
    Language,
    RepositoryRef,
    ServiceType,
    Severity,
    Topology,
)
from cloudpilot_ai.deployment.dockerfile import GenerationOutcome
from cloudpilot_ai.ontology import classify_port_source

ANALYZER_VERSION = "cloudpilot-analyzer/0.4.0"

# Stacks CloudPilot can plan for (ADR-022). Anything else is reported, not guessed.
PLANNABLE_LANGUAGES = {
    "python",
    "javascript",
    "typescript",
    "java",
    "kotlin",
    "go",
    "ruby",
    "php",
    "csharp",
    "rust",
    "html",
}

DISPLAY = {
    "postgresql": "PostgreSQL",
    "mysql": "MySQL",
    "mariadb": "MariaDB",
    "mongodb": "MongoDB",
    "redis": "Redis",
    "memcached": "Memcached",
    "kafka": "Kafka",
    "rabbitmq": "RabbitMQ",
    "elasticsearch": "Elasticsearch/OpenSearch",
    "minio": "MinIO (S3-compatible)",
    "nats": "NATS",
    "cassandra": "Cassandra",
    "sqlite": "SQLite",
    "s3": "S3",
    "sqs": "SQS",
    "dynamodb": "DynamoDB",
}


def _resolve_services(facts: Facts) -> list[ServiceCandidate]:
    kept = reportable_service_candidates(facts)

    # Keep duplicate display-name handling in assembly only.
    used: set[str] = set()

    for svc in kept:
        base = svc.name or "app"
        candidate = base
        suffix = 2

        while candidate in used:
            tail = f"-{suffix}"
            candidate = f"{base[: 255 - len(tail)]}{tail}"
            suffix += 1

        svc.name = candidate
        used.add(candidate)

    return kept


def _apply_answers(
    facts: Facts,
    services: list[ServiceCandidate],
    answers: dict[str, str],
) -> None:
    for svc in services:
        value = answers.get(f"port:{svc.name}", "").strip().lower()

        if value.isdigit() and 0 < int(value) < 65536:
            svc.set_port(int(value), 1.0, "answered by the user")

            if svc.service_type in {None, ServiceType.WORKER}:
                svc.service_type = ServiceType.API
                svc.assumed_worker = None

        elif value in {"none", "worker", "no"} and svc.service_type in {
            None,
            ServiceType.WORKER,
        }:
            svc.service_type = ServiceType.WORKER
            svc.assumed_worker = None


def _settle_secrets(facts: Facts, answers: dict[str, str]) -> None:
    """A committed secret blocks until a person decides about each file."""
    remaining = []

    for finding in facts.blockers:
        path = finding.evidence[0].file_path if finding.evidence else ""
        choice = answers.get(f"secret:{path}", "").strip().lower()

        if finding.code != "SECRET_COMMITTED" or choice not in {"rotated", "not-a-secret"}:
            remaining.append(finding)
            if finding.code == "SECRET_COMMITTED":
                facts.ask(
                    f"secret:{path}",
                    f"{path} seems to contain a secret. Anyone who can read the repository or "
                    "its history has it. What did you do about it?",
                    options={
                        "rotated": "I replaced the credential; the committed one no longer works",
                        "not-a-secret": "It is a test value, not a real credential",
                    },
                )
            continue

        facts.finding(
            "SECRET_ACCEPTED",
            Severity.WARNING,
            f"{finding.message} You answered: "
            + ("the credential was replaced." if choice == "rotated" else "it is a test value."),
            evidence=list(finding.evidence),
        )

    facts.blockers[:] = remaining


def _settle_engine(facts: Facts, answers: dict[str, str]) -> None:
    """Several SQL engines in one repository are alternatives: create one, never all."""
    found = sorted(MANAGED_DATABASES.keys() & set(facts.data_stores))

    if len(found) < 2:
        return

    choice = answers.get("datastore:engine", "").strip().lower()
    # Spring profiles: the application starts on an in-memory database unless one is chosen.
    in_memory = any(d.name.split(":")[-1] == "h2" for d in facts.dependencies) and any(
        re.search(r"(^|/)application-(mysql|postgres\w*|mariadb)\.(properties|ya?ml)$", path)
        for path in facts.snapshot.kinds
    )
    options = {engine: f"Managed {DISPLAY[engine]}" for engine in found}

    if in_memory:
        options["none"] = "None: keep the in-memory database, data is lost on every release"
        choice = choice or "none"

    if in_memory or choice not in options:
        facts.ask(
            "datastore:engine",
            f"The application supports {' and '.join(DISPLAY[e] for e in found)}. "
            "Which database should CloudPilot create?",
            required=not in_memory,
            options=options,
        )

    if choice not in options:
        return

    for engine in found:
        if engine != choice:
            facts.data_stores.pop(engine)

    if choice == "none":
        facts.finding(
            "IN_MEMORY_DATABASE",
            Severity.WARNING,
            "The application starts on its in-memory database: data is lost on every release.",
            action="Answer the database question to create a managed one, and set "
            "SPRING_PROFILES_ACTIVE to the matching profile.",
        )


# Stores CloudPilot does not create, and the variable an application usually reads their address
# from. Many teams already have one, for example MongoDB Atlas.
BRING_YOUR_OWN = {
    "mongodb": "MONGODB_URI",
    "elasticsearch": "ELASTICSEARCH_URL",
    "kafka": "KAFKA_BROKERS",
    "rabbitmq": "RABBITMQ_URL",
    "cassandra": "CASSANDRA_HOSTS",
    "nats": "NATS_URL",
    "memcached": "MEMCACHED_URL",
}


def _settle_existing_stores(facts: Facts, answers: dict[str, str]) -> None:
    for engine in sorted(BRING_YOUR_OWN.keys() & set(facts.data_stores)):
        name = DISPLAY[engine]
        choice = answers.get(f"datastore:{engine}", "").strip().lower()
        if choice not in {"existing", "not-needed"}:
            facts.ask(
                f"datastore:{engine}",
                f"CloudPilot does not create {name}. How will the application get it?",
                required=False,
                options={
                    "existing": f"I have {name}; I will give its address as a variable",
                    "not-needed": "The application runs without it",
                },
            )
            continue
        store = facts.data_stores.pop(engine)
        if choice == "existing":
            known = sorted(
                v for v in facts.env_vars if engine[:5] in v.lower() or v == BRING_YOUR_OWN[engine]
            )
            variable = known[0] if known else BRING_YOUR_OWN[engine]
            facts.finding(
                "EXISTING_DATA_STORE",
                Severity.WARNING,
                f"The application uses your own {name}.",
                evidence=list(store.evidence),
                action=f"Set {variable} in every environment, let {name} accept connections from "
                "the internet with a password, and open its port in the environment's settings.",
            )


def _workers(
    facts: Facts, services: list[ServiceCandidate], outcomes: dict[str, GenerationOutcome]
) -> list[DetectedService]:
    """Commands that run beside a service in its image, as services of their own."""
    by_root = {s.root: s for s in services if not s.files_only}
    used = {s.name for s in services}
    found = []
    for process in facts.processes:
        owner = by_root.get(process.root)
        if owner is None or not (
            owner.dockerfile or (owner.name in outcomes and outcomes[owner.name].generated)
        ):
            continue
        name = process.name if process.name not in used else f"{owner.name}-{process.name}"
        if name in used:
            continue
        used.add(name)
        found.append(
            DetectedService(
                name=name,
                service_type=ServiceType.WORKER,
                language=owner.language,
                framework=owner.framework,
                path=owner.root,
                has_dockerfile=owner.dockerfile is not None,
                metadata={"runs_in": owner.name, "start_command": process.command},
                confidence=0.85,
                evidence=[process.evidence],
            )
        )
    return found


def _languages(facts: Facts) -> list[Language]:
    total = sum(facts.snapshot.language_bytes.values()) or 1
    out = []

    for name, size in facts.snapshot.language_bytes.most_common(12):
        share = round(100 * size / total, 1)

        if share < 1:
            continue

        sample = next(
            (
                p
                for p in sorted(facts.snapshot.kinds)
                if LANGUAGE_BY_EXT.get(posixpath.splitext(p)[1].lower()) == name
            ),
            None,
        )

        out.append(
            Language(
                name=name,
                share_percent=share,
                confidence=0.95,
                evidence=[facts.evidence(sample, "file_extensions")] if sample else [],
            )
        )

    return out


def _recommend(
    facts: Facts,
    services: list[ServiceCandidate],
    dockerfiles: dict[str, GenerationOutcome],
    workers: list[DetectedService],
) -> DeploymentRecommendation:
    stores = sorted(facts.data_stores)

    runnable = [
        s
        for s in services
        if s.service_type
        in {
            ServiceType.API,
            ServiceType.WEB,
            ServiceType.WORKER,
        }
    ]

    if not runnable:
        return DeploymentRecommendation(
            method="unsupported",
            reasoning=(
                "No runnable service was found (no web framework, server start script, "
                "Dockerfile or static index.html), so there is nothing to deploy yet."
            ),
            automated_by_cloudpilot=False,
            confidence=0.6,
        )

    servers = [s for s in runnable if not s.files_only]

    if not servers:
        needs_build = [s.name for s in runnable if s.needs_build]

        ready = [s for s in runnable if s.name in dockerfiles and dockerfiles[s.name].generated]
        reasons = [
            "Only static files were found: a private bucket behind CloudFront serves them without "
            "a server, for close to nothing."
        ]

        if needs_build:
            reasons.append(f"CloudPilot builds {', '.join(needs_build)} first.")
        if len(runnable) > 1:
            reasons.append("One site can be deployed per environment.")

        return DeploymentRecommendation(
            method="static_site",
            reasoning=" ".join(reasons)[:1000],
            services=[s.name for s in runnable][:50],
            automated_by_cloudpilot=len(runnable) == 1 and len(ready) == 1,
            confidence=0.85,
        )

    reasons = []
    automated = True

    reachable = [s for s in servers if s.service_type is not ServiceType.WORKER]
    background = [s.name for s in servers if s.service_type is ServiceType.WORKER]
    background += [w.name for w in workers]

    if not reachable:
        automated = False
        reasons.append(
            f"Only background work was found ({', '.join(background)}); CloudPilot needs a "
            "service that answers HTTP."
        )
    elif len(reachable) == 1:
        reasons.append(
            f"One {reachable[0].framework or reachable[0].language or 'container'} service "
            f"({reachable[0].name}) runs well as a container on ECS Fargate behind CloudFront."
        )
    else:
        reasons.append(
            f"{len(reachable)} services ({', '.join(s.name for s in reachable[:8])}) run as "
            "containers on ECS Fargate behind one address, each with a path of its own."
        )
    if reachable and background:
        reasons.append(f"{', '.join(background[:8])} runs beside them without an address.")
    sites = [s.name for s in runnable if s.files_only]
    if sites:
        reasons.append(f"{', '.join(sites)} is served as files by the same address.")

    written = [s.name for s in servers if s.name in dockerfiles and dockerfiles[s.name].generated]
    missing_docker = [s.name for s in servers if not s.dockerfile and s.name not in written]

    if written:
        reasons.append(
            f"CloudPilot wrote a Dockerfile for {', '.join(written[:8])}; review it before the "
            "first deployment."
        )

    if missing_docker:
        automated = False

        reasons.append(f"No Dockerfile for {', '.join(missing_docker[:8])}.")

    missing_stores = not_automated(set(stores))

    if missing_stores:
        automated = False

        reasons.append(
            f"Needs {', '.join(DISPLAY.get(e, e) for e in missing_stores)}, which CloudPilot does "
            "not create (it creates PostgreSQL, MySQL and Redis)."
        )

    for engine in sorted(MANAGED_DATABASES.keys() & set(stores)):
        reasons.append(f"{DISPLAY[engine]} maps to Amazon RDS.")
    if MANAGED_CACHES & set(stores):
        reasons.append("Redis maps to Amazon ElastiCache.")

    return DeploymentRecommendation(
        method="container",
        reasoning=" ".join(reasons)[:1000],
        services=[s.name for s in servers][:50],
        automated_by_cloudpilot=automated,
        confidence=0.8 if automated else 0.7,
    )


def _summary(
    facts: Facts,
    services: list[ServiceCandidate],
    rec: DeploymentRecommendation,
) -> str:
    if not services:
        return "No deployable service was detected."

    stacks = Counter(
        f"{(s.language or '?').capitalize()}/{s.framework}"
        if s.framework
        else (s.language or "container").capitalize()
        for s in services
    )

    stack_text = ", ".join(f"{n} x {k}" if n > 1 else k for k, n in stacks.most_common(6))

    head = (
        f"Monorepo with {len(services)} services ({stack_text})"
        if len(services) > 1
        else f"{stack_text} application"
    )

    parts = [head]

    if facts.data_stores:
        parts.append(
            "data stores: " + ", ".join(DISPLAY.get(e, e) for e in sorted(facts.data_stores))
        )

    tooling = [
        k
        for k, flag in (
            (
                "Docker Compose",
                any(c.kind == "compose" for c in facts.config_files),
            ),
            (
                "CI",
                any(c.kind == "ci" for c in facts.config_files),
            ),
            (
                "Terraform",
                any(c.kind == "terraform" for c in facts.config_files),
            ),
            (
                "Kubernetes manifests",
                any(c.kind == "k8s" for c in facts.config_files),
            ),
        )
        if flag
    ]

    if tooling:
        parts.append(", ".join(tooling) + " present")

    parts.append(f"recommended: {rec.method.replace('_', ' ')}")

    return ("; ".join(parts) + ".")[:1000]


def assemble(
    facts: Facts,
    *,
    repository: RepositoryRef,
    answers: dict[str, str],
    duration_ms: int,
    model: str | None,
) -> AnalysisReport:
    if facts.topology is not None and is_platform(facts.topology):
        topology = facts.topology
        detected = platform.describe(facts, topology, answers)
        _settle_secrets(facts, answers)
        _tell_truncated(facts)
        return _report(
            facts,
            detected,
            platform.recommend(facts, topology),
            repository=repository,
            summary=platform.summary(topology),
            overall=0.85,
            duration_ms=duration_ms,
            model=model,
            topology=topology,
        )
    services = _resolve_services(facts)

    _apply_answers(facts, services, answers)
    _settle_secrets(facts, answers)
    _settle_engine(facts, answers)
    _settle_existing_stores(facts, answers)

    if not services:
        facts.finding(
            "NO_DEPLOYABLE_SERVICE",
            Severity.BLOCKER,
            "No runnable service was found: no web framework, start script, "
            "Dockerfile or static site.",
            action="Point CloudPilot at the directory that contains the application.",
        )

    dockerfiles = plan_dockerfiles(facts, services, answers)
    migrations = plan_migrations(facts, services, answers)

    for svc in services:
        runnable_http = (
            svc.service_type in {ServiceType.API, ServiceType.WEB} and not svc.files_only
        )

        if svc.root in facts.escalations and not svc.static_site and svc.port is None:
            facts.ask(
                f"port:{svc.name}",
                f"A model cannot settle '{svc.name}' ({svc.root}): "
                f"{facts.escalations[svc.root]} "
                "Answer its port, or 'none' if it is a background worker.",
            )

        if runnable_http and svc.port is None:
            facts.ask(
                f"port:{svc.name}",
                f"Which port does the service '{svc.name}' ({svc.root}) listen on?",
            )

        if svc.assumed_worker:
            facts.ask(
                f"port:{svc.name}",
                f"'{svc.name}' publishes no port in {svc.assumed_worker}, so it will run in the "
                "background. If it accepts HTTP requests, answer its port.",
                required=False,
            )

        if svc.service_type is None and not svc.static_site:
            facts.ask(
                f"port:{svc.name}",
                f"Does '{svc.name}' ({svc.root}) accept HTTP requests? "
                "Answer its port, or 'none' if it is a background worker.",
            )

        if runnable_http and svc.health is None:
            facts.finding(
                "NO_HEALTH_ENDPOINT",
                Severity.WARNING,
                f"No health-check route was found for '{svc.name}'.",
                evidence=svc.evidence[:1],
                action="Add a lightweight GET /health route so the load balancer can check it.",
            )

        if svc.language and svc.language not in PLANNABLE_LANGUAGES and svc.dockerfile is None:
            facts.unsupported_tech(
                svc.language,
                f"'{svc.name}' is written in {svc.language} and has no Dockerfile; "
                "CloudPilot can only plan it when it ships as a container.",
            )

    server_dbs = {
        "postgresql",
        "mysql",
        "mariadb",
        "mongodb",
        "cassandra",
        "dynamodb",
    }

    if "sqlite" in facts.data_stores and server_dbs & set(facts.data_stores):
        sqlite = facts.data_stores.pop("sqlite")

        facts.finding(
            "SQLITE_DEV_FALLBACK",
            Severity.INFO,
            "SQLite is used next to a server database, presumably for local development; "
            "it is not part of the deployment.",
            evidence=list(sqlite.evidence),
        )

    stores = set(facts.data_stores)

    if "sqlite" in stores and not stores - {"sqlite", "s3", "minio"}:
        choice = answers.get("datastore:sqlite", "").strip().lower()

        if choice in {"postgresql", "keep"}:
            if choice == "postgresql":
                sqlite = facts.data_stores.pop("sqlite")
                facts.data_store(
                    "postgresql",
                    "answered by the user",
                    1.0,
                    sqlite.evidence[0]
                    if sqlite.evidence
                    else facts.evidence("README.md", "user_answer"),
                )
            facts.finding(
                "SQLITE_PRIMARY_DATABASE",
                Severity.WARNING,
                "SQLite is the only database. "
                + (
                    "You chose managed PostgreSQL instead."
                    if choice == "postgresql"
                    else "You chose to keep it: its data is lost whenever a container is replaced."
                ),
            )

        else:
            facts.finding(
                "REQUIRES_LOCAL_ONLY_RESOURCE",
                Severity.BLOCKER,
                "SQLite is the only database; container file systems are not durable.",
                evidence=list(facts.data_stores["sqlite"].evidence),
                action=(
                    "Answer whether to use managed PostgreSQL instead, then re-run the analysis."
                ),
            )

            facts.ask(
                "datastore:sqlite",
                "SQLite keeps its data in a file that is lost whenever a container is replaced. "
                "Which database should this application use?",
                options={
                    "postgresql": "Managed PostgreSQL (the code must read DATABASE_URL)",
                    "keep": "Keep SQLite and accept losing its data on every release",
                },
            )

    _tell_truncated(facts)

    workers = _workers(facts, services, dockerfiles)
    recommendation = _recommend(facts, services, dockerfiles, workers)

    confidences = [s.confidence for s in services] or [0.3]

    overall = sum(confidences) / len(confidences) * (0.85 if facts.snapshot.truncated else 1.0)

    detected = [
        DetectedService(
            name=s.name,
            service_type=s.service_type or ServiceType.OTHER,
            language=s.language,
            framework=s.framework,
            path=s.root,
            port=s.port,
            has_dockerfile=s.dockerfile is not None,
            health_endpoint=s.health,
            metadata={
                "port_source": s.port_source,
                "port_confidence": round(s.port_confidence, 2),
                # FIX: classify the source of the detected port.
                "port_kind": (classify_port_source(s.port_source).value if s.port_source else None),
                "dockerfile": s.dockerfile,
                "build_context": s.build_context,
                "static_site": s.static_site,
                "needs_build": s.needs_build,
                "compose_service": s.compose_name,
                "start_command": s.entry_command,
                "serves_api_path": s.serves_api_path,
                "release_command": migrations.get(s.name),
            },
            confidence=round(min(1.0, s.confidence), 2),
            evidence=s.evidence[:10],
        )
        for s in services[:50]
    ] + workers[:20]

    return _report(
        facts,
        detected,
        recommendation,
        repository=repository,
        summary=_summary(facts, services, recommendation),
        overall=overall,
        duration_ms=duration_ms,
        model=model,
        dockerfiles=[o.generated for o in dockerfiles.values() if o.generated],
    )


def _tell_truncated(facts: Facts) -> None:
    if facts.snapshot.truncated:
        facts.finding(
            "ANALYSIS_TRUNCATED",
            Severity.INFO,
            f"Only part of the repository was read "
            f"({len(facts.snapshot.files)} of {facts.snapshot.listed} files); "
            "results may be incomplete.",
        )


def _report(
    facts: Facts,
    detected: list[DetectedService],
    recommendation: DeploymentRecommendation,
    *,
    repository: RepositoryRef,
    summary: str,
    overall: float,
    duration_ms: int,
    model: str | None,
    dockerfiles: Sequence[GeneratedDockerfile] = (),
    topology: Topology | None = None,
) -> AnalysisReport:
    def _fw_kind(
        raw: str,
    ) -> Literal["backend", "frontend", "fullstack", "worker", "test", "other"]:
        if raw == "backend":
            return "backend"
        if raw == "frontend":
            return "frontend"
        if raw == "fullstack":
            return "fullstack"
        if raw == "worker":
            return "worker"
        if raw == "test":
            return "test"
        return "other"

    frameworks = [
        Framework(
            name=h.name,
            version=h.version,
            kind=_fw_kind(h.kind),
            confidence=round(h.confidence, 2),
            evidence=h.evidence[:10],
        )
        for h in sorted(facts.frameworks.values(), key=lambda h: h.name)[:100]
    ]

    return AnalysisReport(
        repository=repository,
        summary=summary,
        languages=_languages(facts),
        frameworks=frameworks,
        services=detected,
        dependencies=facts.dependencies[:2000],
        config_files=facts.config_files[:200],
        entry_points=facts.entry_points[:100],
        data_stores=[facts.data_stores[k] for k in sorted(facts.data_stores)][:50],
        env_vars=[facts.env_vars[k] for k in sorted(facts.env_vars)][:500],
        blockers=facts.blockers[:100],
        warnings=facts.warnings[:200],
        missing_info=facts.missing[:50],
        unsupported=facts.unsupported[:50],
        recommendation=recommendation,
        dockerfiles=list(dockerfiles)[:50],
        topology=topology,
        overall_confidence=round(min(1.0, overall), 2),
        meta=AnalysisMeta(
            analyzer_version=ANALYZER_VERSION,
            files_scanned=len(facts.snapshot.files),
            files_skipped=facts.snapshot.skipped,
            skip_reasons=dict(facts.snapshot.skip_reasons),
            truncated=facts.snapshot.truncated,
            duration_ms=duration_ms,
            model=model,
        ),
    )
