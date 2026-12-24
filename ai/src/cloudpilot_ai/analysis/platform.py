"""The report about an application of many containers. Its services are the containers that its
authors describe, and what a person is asked is what that description leaves open."""

from __future__ import annotations

import re

from cloudpilot_ai.analysis.facts import Facts
from cloudpilot_ai.analysis.files import Kind
from cloudpilot_ai.analysis.migrations import MIGRATES, plan_for_images, plan_migrations
from cloudpilot_ai.analysis.topology.build import LABELS
from cloudpilot_ai.contracts import (
    DataStore,
    DeploymentRecommendation,
    DetectedService,
    EnvVar,
    ServiceType,
    Severity,
    Topology,
    Workload,
)
from cloudpilot_ai.words import counted

_NAME = re.compile(r"^[A-Z_][A-Z0-9_]*$")
_STORES = set(DataStore.model_fields["engine"].annotation.__args__)  # type: ignore[union-attr]
_NAMES = {"postgresql": "Amazon RDS for PostgreSQL", "mysql": "Amazon RDS for MySQL"}


def describe(facts: Facts, topology: Topology, answers: dict[str, str]) -> list[DetectedService]:
    """The services of the report. Findings and questions go into ``facts``."""
    migrations = _migrations(facts, topology, answers)
    found = [_service(facts, w, migrations) for w in topology.workloads if w.role != "store"]
    _settle_stores(facts, topology)
    _settle_committed(facts)
    facts.unsupported.clear()  # every container brings its own runtime
    # what the code reads and the description never mentions may have a value of its own: listed
    given = {name for w in topology.workloads for name in [*w.environment, *w.accepts]}
    left = [v for n, v in sorted(facts.env_vars.items()) if n not in given][:40]
    read = {v.name: v.model_copy(update={"required": False}) for v in left}
    facts.env_vars = read | {
        v.name: EnvVar(name=v.name, required=v.required, referenced_in=", ".join(v.used_by)[:255])
        for v in topology.variables
        if _NAME.match(v.name)
    }
    for workload in topology.workloads:
        _check(facts, workload)
    for name, why in topology.left_out.items():
        facts.finding("LEFT_OUT", Severity.INFO, f"{name} is not part of the deployment: {why}.")
    for workload in topology.workloads:
        if workload.role == "store":
            facts.finding(
                "DATA_IN_A_CONTAINER",
                Severity.WARNING,
                f"{workload.name} keeps its data in its container: a restart or a release of it "
                "starts empty.",
                evidence=list(workload.evidence),
                action="Fine for development. For real data answer that you have your own.",
            )
    return found


def _service(facts: Facts, workload: Workload, migrations: dict[str, str]) -> DetectedService:
    code = next((s for s in facts.services.values() if s.name == workload.service), None)
    kind = {"service": ServiceType.API, "worker": ServiceType.WORKER, "job": ServiceType.WORKER}
    front = workload.public and (code is None or code.service_type in {None, ServiceType.WEB})
    return DetectedService(
        name=workload.name,
        service_type=ServiceType.WEB if front else kind[workload.role],
        language=code.language if code else None,
        framework=code.framework if code else None,
        path=code.root if code else workload.context,
        port=workload.ports[0].number if workload.ports else None,
        has_dockerfile=workload.dockerfile is not None,
        health_endpoint=workload.health_path,
        metadata={
            "port_source": workload.evidence[0].file_path if workload.evidence else None,
            "dockerfile": workload.dockerfile,
            "build_context": workload.context,
            "image": workload.image,
            "role": workload.role,
            "public": workload.public,
            "compose_service": workload.name,
            "release_command": migrations.get(workload.name),
        },
        confidence=0.9,
        evidence=workload.evidence[:10],
    )


def _migrations(facts: Facts, topology: Topology, answers: dict[str, str]) -> dict[str, str]:
    """Commands before a release, for services whose authors did not say how the tables come."""
    if topology.database is None or any(w.role == "job" for w in topology.workloads):
        return {}
    wanted: dict[str, str] = {}
    images = []
    for workload in topology.workloads:
        said = " ".join([*(workload.entrypoint or []), *(workload.command or [])])
        asks_data = any("{{DB_" in v for v in workload.environment.values())
        if workload.role != "service" or not asks_data or MIGRATES.search(said):
            continue
        if workload.service:
            wanted.setdefault(workload.service, workload.name)
        elif workload.image:
            images.append(workload.name)
    services = [s for s in facts.services.values() if s.name in wanted]
    own = plan_migrations(facts, services, answers)
    return {wanted[name]: command for name, command in own.items()} | plan_for_images(
        facts, images, answers
    )


def _settle_stores(facts: Facts, topology: Topology) -> None:
    engines = {w.engine for w in topology.workloads if w.engine}
    engines |= {topology.database} if topology.database else set()
    engines |= {"redis"} if topology.cache else set()
    engines |= {"s3"} if topology.buckets else set()
    kept = {}
    for engine in sorted(str(e) for e in engines):
        kind = engine if engine in _STORES else "other"
        known = facts.data_stores.get(kind)
        evidence = next((w.evidence for w in topology.workloads if w.engine == engine), [])
        kept[kind] = (
            known
            or DataStore(
                engine=kind,  # type: ignore[arg-type]
                inferred_from=topology.sources[0][:255],
                confidence=0.95,
                evidence=list(evidence),
            )
        )
    facts.data_stores = kept


def _settle_committed(facts: Facts) -> None:
    """A password in Compose, in manifests or in the ``.env`` beside them opens the containers on a
    developer's machine. The deployment makes its own and never reads these."""
    kinds, remaining = {Kind.COMPOSE, Kind.K8S, Kind.ENV_FILE}, []
    for finding in facts.blockers:
        path = finding.evidence[0].file_path if finding.evidence else ""
        detector = finding.evidence[0].detector if finding.evidence else ""
        ours = facts.snapshot.kinds.get(path) in kinds or path.endswith(".env")
        if (
            finding.code != "SECRET_COMMITTED"
            or not ours
            or not detector.startswith(("secret:value of", "secret:embedded"))
        ):
            remaining.append(finding)
            continue
        facts.finding(
            "COMMITTED_SECRET_NOT_USED",
            Severity.WARNING,
            f"{finding.message} The deployment does not use it: it makes a value of its own.",
            evidence=list(finding.evidence),
            action="If the same value opens anything else, replace it there.",
        )
    facts.blockers[:] = remaining


def _check(facts: Facts, workload: Workload) -> None:
    if workload.dockerfile and not facts.snapshot.exists(workload.dockerfile):
        facts.finding(
            "DOCKERFILE_MISSING",
            Severity.BLOCKER,
            f"{workload.name} is built from {workload.dockerfile}, which is not in the repository.",
            evidence=list(workload.evidence),
            action="Commit the file, or choose another description of the application.",
        )
    if workload.public and not workload.ports:
        facts.ask(f"port:{workload.name}", f"Which port does '{workload.name}' listen on?")
    if workload.public and workload.health_path is None:
        facts.finding(
            "NO_HEALTH_ENDPOINT",
            Severity.WARNING,
            f"No health-check route was found for '{workload.name}'.",
            evidence=list(workload.evidence),
            action="Add a lightweight GET /health route so the load balancer can check it.",
        )


def recommend(facts: Facts, topology: Topology) -> DeploymentRecommendation:
    own = [w for w in topology.workloads if w.role != "store"]
    public = [w.name for w in own if w.public]
    inner = [w for w in own if not w.public and w.role == "service"]
    stores = [w for w in topology.workloads if w.role == "store"]
    said = [
        f"{topology.sources[-1]} describes {counted(len(own), 'container')}. {', '.join(public)} "
        f"{'answers' if len(public) == 1 else 'answer'} visitors"
        + (f"; {counted(len(inner), 'service')} speak to each other in private." if inner else ".")
    ]
    if topology.database:
        many = len(topology.databases)
        said.append(
            f"{_NAMES[topology.database]} holds "
            + (
                f"{many} databases, one for each service that has its own."
                if many > 1
                else "the data."
            )
        )
    if topology.cache:
        said.append("Redis maps to Amazon ElastiCache.")
    if topology.buckets:
        said.append(f"Files go to Amazon S3 ({counted(len(topology.buckets), 'bucket')}).")
    if stores:
        names = [LABELS.get(str(w.engine), w.name) for w in stores[:6]]
        said.append(f"{', '.join(names)}: in a container of the environment.")
    return DeploymentRecommendation(
        method="container",
        reasoning=" ".join(said)[:1000],
        services=[w.name for w in own][:50],
        automated_by_cloudpilot=not facts.blockers,
        confidence=0.85,
    )


def summary(topology: Topology) -> str:
    own = [w for w in topology.workloads if w.role != "store"]
    parts = [
        f"Application of {counted(len(own), 'container')} from {', '.join(topology.sources[:3])}"
    ]
    stores = [w.engine or w.name for w in topology.workloads if w.role == "store"]
    data = ([topology.database] if topology.database else []) + (
        ["redis"] if topology.cache else []
    )
    if data or stores:
        parts.append("data stores: " + ", ".join([*data, *stores]))
    parts.append("recommended: container")
    return ("; ".join(parts) + ".")[:1000]
