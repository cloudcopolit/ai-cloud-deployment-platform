"""The design of an application of many containers, from the topology that its analysis found. Each
container is a service of its own; they know each other by the names their authors gave them, one
answers visitors, and Amazon runs the databases, the cache and the buckets."""

from __future__ import annotations

import posixpath
import re
from collections.abc import Mapping
from dataclasses import dataclass

from cloudpilot_ai.architecture.presets import PRESETS, at_least
from cloudpilot_ai.contracts import (
    AnalysisReport,
    Assumption,
    Component,
    ComponentType,
    DetectedService,
    Finding,
    Impact,
    ServiceType,
    Severity,
    Topology,
    Workload,
)

Config = dict[str, str | int | float | bool | list[str] | None]
MAX_CONTAINERS = 40
RUNTIME_WITH_A_HEAP = {"java", "kotlin", "scala", "csharp", "fsharp"}
SETUP = "db-setup"
# the client of each engine, from Amazon's public copy of Docker's official images
CLIENTS = {
    "postgres": "public.ecr.aws/docker/library/postgres:17-alpine",
    "mysql": "public.ecr.aws/docker/library/mysql:8.4",
}
_POSTGRES_SETUP = r"""set -e
ask() { psql -tAc "$1"; }
for name in $DATABASES; do
  [ "$(ask "SELECT 1 FROM pg_database WHERE datname = '$name'")" = 1 ] || createdb "$name"
done
ask "CREATE TABLE IF NOT EXISTS cloudpilot_setup (name text PRIMARY KEY)"
for file in /cloudpilot/*; do
  [ -f "$file" ] || continue
  name=${file##*/}
  [ -z "$(ask "SELECT 1 FROM cloudpilot_setup WHERE name = '$name'")" ] || continue
  echo "running $name"
  case $name in
    *.sql) PGDATABASE=$POSTGRES_DB psql -f "$file" ;;
    *) PGDATABASE=$POSTGRES_DB sh "$file" || echo "$name ended with an error" ;;
  esac
  ask "INSERT INTO cloudpilot_setup (name) VALUES ('$name')"
done
echo "the databases are ready"
"""
_MYSQL_SETUP = r"""set -e
ask() { mysql -N -B -h "$DB_HOST" -P "$DB_PORT" -u "$DB_USER" "${2:-app}" -e "$1"; }
for name in $DATABASES; do ask "CREATE DATABASE IF NOT EXISTS \`$name\`"; done
ask "CREATE TABLE IF NOT EXISTS cloudpilot_setup (name varchar(255) PRIMARY KEY)"
for file in /cloudpilot/*; do
  [ -f "$file" ] || continue
  name=${file##*/}
  [ -z "$(ask "SELECT 1 FROM cloudpilot_setup WHERE name = '$name'")" ] || continue
  echo "running $name"
  case $name in
    *.sql) mysql -f -h "$DB_HOST" -P "$DB_PORT" -u "$DB_USER" "$MYSQL_DATABASE" < "$file" ;;
    *) sh "$file" || echo "$name ended with an error" ;;
  esac
  ask "INSERT INTO cloudpilot_setup (name) VALUES ('$name')"
done
echo "the databases are ready"
"""


@dataclass(frozen=True)
class Placed:
    """A workload, its name in AWS, and the workload whose image it runs."""

    workload: Workload
    name: str
    image_of: str


def names_of(topology: Topology) -> dict[str, str]:
    """Names for AWS: 2 to 20 small letters, digits and dashes."""
    taken = {"vpc", "cdn", "balancer", "db", "cache", "secrets", "logs", "registry", "site"}
    taken |= {
        "names",
        "folders",
        "exec",
        "task",
        "app-db",
        SETUP,
        *(f"bucket-{b.name}" for b in topology.buckets),
    }
    found = {}
    for workload in topology.workloads:
        base = re.sub(r"[^a-z0-9]+", "-", workload.name.lower()).strip("-") or "app"
        base = base if re.match(r"[a-z]", base) and base not in taken else f"app-{base}"
        base = base[:20].strip("-") if len(base) > 1 else f"app-{base}"
        name, number = base, 2
        while name in taken:
            name = f"{base[:17].strip('-')}-{number}"
            number += 1
        taken.add(name)
        found[workload.name] = name
    return found


def placed(topology: Topology) -> list[Placed]:
    names, found = names_of(topology), []
    owners: dict[tuple[object, ...], str] = {}
    for w in topology.workloads:
        inside = (tuple(sorted(w.build_args.items())), tuple(sorted(w.files.items())))
        recipe = (w.image, w.dockerfile, w.context, w.target, *inside)
        found.append(Placed(w, names[w.name], owners.setdefault(recipe, names[w.name])))
    return found


def service_of(report: AnalysisReport, workload: Workload) -> DetectedService:
    found = next((s for s in report.services if s.name == workload.name), None)
    return found or DetectedService(
        name=workload.name,
        service_type=ServiceType.DATABASE,
        port=workload.ports[0].number if workload.ports else None,
        metadata={"image": workload.image},
        confidence=0.9,
    )


def least_size(workload: Workload, service: DetectedService) -> tuple[int, int]:
    """What it needs to run at all: the limit its authors set, and room for the helper that knows
    the names of the others."""
    size = PRESETS["development"]
    wanted = workload.memory_mb or 0
    if service.language in RUNTIME_WITH_A_HEAP or workload.engine in {"kafka", "mongodb"}:
        wanted = max(wanted, 900)
    if workload.engine in {"elasticsearch", "clickhouse", "cassandra"}:
        wanted = max(wanted, 1800)
    if workload.engine == "sqlserver":  # it refuses to start with less than 2 GB for itself
        wanted = max(wanted, 2900)
    return at_least(
        size.cpu, size.memory, (size.cpu, min(wanted + 64, 16384) if wanted > 448 else 0)
    )


def front_of(topology: Topology) -> Workload | None:
    """The container behind the main address; every other public one has an address of its own."""
    public = [w for w in topology.workloads if w.public]
    # Immich publishes its server and its machine learning; the first is what people open
    likely = (
        r"(^|[-_])(gateway|proxy|nginx|frontend|front|web|www|app|storefront|ui)([-_]|$)",
        r"(^|[-_])(server|api|backend|main)([-_]|$)",
    )

    def rank(workload: Workload) -> int:
        fits = (re.search(pattern, workload.name, re.I) is not None for pattern in likely)
        return next((n for n, fit in enumerate(fits) if fit), len(likely))

    return min(public, key=lambda w: (rank(w), w.name), default=None)


# Spring Cloud tells a registry "this is my address", and takes it from the first network card. In
# a task with names that one is a card of AWS itself, 169.254.172.2, the same for everybody
REGISTRIES = re.compile(r"spring-cloud-starter-(netflix-eureka|consul|zookeeper|alibaba-nacos)")
OWN_ADDRESS = {"SPRING_CLOUD_INETUTILS_PREFERREDNETWORKS": "10."}


def uses_a_registry(report: AnalysisReport) -> bool:
    return any(REGISTRIES.search(d.name) for d in report.dependencies)


def _filled(text: str, addresses: Mapping[str, str]) -> str:
    return re.sub(
        r"\{\{URL_OF:([^}]+)\}\}", lambda m: f"{{{{{addresses.get(m[1], 'APP_URL')}}}}}", text
    )


def _calls(workload: Workload, others: Mapping[str, str]) -> list[str]:
    """The containers whose names stand in its environment."""
    text = "\n".join(workload.environment.values())
    return sorted(
        aws
        for name, aws in others.items()
        if name != workload.name
        and re.search(rf"(?<![\w.-]){re.escape(name)}(?=[:/]|$)", text, re.M)
    )


def address_name(name: str) -> str:
    return f"URL_{name.upper().replace('-', '_')}"


def container(
    report: AnalysisReport,
    topology: Topology,
    place: Placed,
    names: Mapping[str, str],
    main: str | None,
    release_command: str | None,
) -> Component:
    w, service = place.workload, service_of(report, place.workload)
    size = PRESETS["development"]
    cpu, memory = at_least(size.cpu, size.memory, least_size(w, service))
    addresses = {n: "APP_URL" if n == main else address_name(names[n]) for n in names if n}
    environment = {k: _filled(v, addresses) for k, v in w.environment.items()}
    if w.role in {"service", "worker"} and uses_a_registry(report):
        environment = OWN_ADDRESS | environment
    said = "\n".join(environment.values())
    needs = ["vpc", "secrets", "registry"]
    needs += ["names"] if w.role != "job" else []
    needs += ["balancer"] if w.public else []
    needs += ["db"] if "{{DB_" in said else []
    needs += ["cache"] if "{{REDIS_" in said else []
    needs += [f"bucket-{b.name}" for b in topology.buckets if _mentions(said, b.name)]
    needs += ["folders"] if w.volumes else []
    after = [names[n] for n in w.after if n in names]
    if "db" in needs and needs_setup(topology):
        after.insert(0, SETUP)
    dockerfile = w.dockerfile
    config: Config = {
        "launch_type": "FARGATE",
        "role": w.role,
        "cpu": cpu,
        "memory": memory,
        "min_tasks": size.min_tasks,
        "max_tasks": size.max_tasks,
        "container_port": w.ports[0].number if w.ports else None,
        "ports": [f"{p.seen_as or p.number}:{p.number}" for p in w.ports],
        "path": "/" if w.public else None,
        "own_address": w.public and w.name != main,
        "health_path": (w.health_path or "/") if w.public else None,
        "health_known": w.health_path is not None and service.framework != "Django"
        if w.public
        else None,
        "health_command": w.health_command,
        "names": [w.name],
        "entrypoint": w.entrypoint,
        "arguments": w.command,
        "environment": [f"{k}={v}" for k, v in environment.items()],
        "accepts": w.accepts,
        "after": after,
        "calls": _calls(w, names),
        "volumes": [f"{n}:{target}" for n, target in w.volumes.items()],
        "image_of": place.image_of,
        "image": w.image,
        "dockerfile": dockerfile,
        "context": w.context,
        "target": w.target,
        "build_args": [f"{k}={v}" for k, v in w.build_args.items()],
        "files": [f"{source}:{target}" for source, target in w.files.items()],
        "service_path": service.path,
        "release_command": release_command,
    }
    told: Config = {"path": config["path"]}
    told |= {k: v for k, v in config.items() if v not in (None, [], "")}
    return Component(
        id=place.name,
        type=ComponentType.ECS_SERVICE,
        serves_service=w.name,
        depends_on=list(dict.fromkeys(needs + after)),
        config=told,
        rationale=_why(w, service, main),
    )


def _mentions(text: str, bucket: str) -> bool:
    return f"{{{{BUCKET_{bucket.upper().replace('-', '_')}" in text


def _why(w: Workload, service: DetectedService, main: str | None) -> str:
    what = service.framework or service.language or w.image or "container"
    if w.role == "store":
        return (
            f"{w.name} ({w.engine}) in a container of its own, reachable by the other containers "
            "only. Its data ends with the container: right for development and tests."
        )[:500]
    if w.role == "job":
        return f"{w.name} ({what}) runs once before each release and ends."[:500]
    if w.public:
        where = (
            "answers visitors" if w.name == main else "answers visitors at an address of its own"
        )
    else:
        where = (
            "works in the background"
            if w.role == "worker"
            else "is reachable by the other containers only"
        )
    return f"{w.name} ({what}) {where}. It runs as Fargate tasks: no servers to manage."[:500]


def needs_setup(topology: Topology) -> bool:
    return topology.databases not in ([], ["app"]) or bool(topology.database_scripts)


def database_setup(topology: Topology, engine: str) -> Component | None:
    """A database server that Amazon runs starts with one empty database. This makes the others, and
    runs the scripts that the authors' own container would have run when it was new."""
    if not needs_setup(topology):
        return None
    main = topology.databases[0] if topology.databases else "app"
    environment = {
        "DATABASES": " ".join(d for d in topology.databases if d != "app"),
        **(
            {
                "PGHOST": "{{DB_HOST}}",
                "PGPORT": "{{DB_PORT}}",
                "PGUSER": "{{DB_USER}}",
                "PGPASSWORD": "{{DB_PASSWORD}}",
                "PGDATABASE": "app",
                "POSTGRES_USER": "{{DB_USER}}",
                "POSTGRES_DB": main,
            }
            if engine == "postgres"
            else {
                "DB_HOST": "{{DB_HOST}}",
                "DB_PORT": "{{DB_PORT}}",
                "DB_USER": "{{DB_USER}}",
                "MYSQL_PWD": "{{DB_PASSWORD}}",
                "MYSQL_DATABASE": main,
            }
        ),
    }
    scripts = [
        f"{path}:/cloudpilot/{number:02d}-{posixpath.basename(path)}"
        for number, path in enumerate(topology.database_scripts, start=1)
    ]
    count = len(topology.databases)
    return Component(
        id=SETUP,
        type=ComponentType.ECS_SERVICE,
        serves_service=SETUP,
        depends_on=["vpc", "db", "registry"],
        config={
            "launch_type": "FARGATE",
            "role": "job",
            "once": True,
            "cpu": 256,
            "memory": 512,
            "path": None,
            "names": [SETUP],
            "arguments": ["sh", "-c", _POSTGRES_SETUP if engine == "postgres" else _MYSQL_SETUP],
            "environment": [f"{k}={v}" for k, v in environment.items()],
            "image_of": SETUP,
            "image": CLIENTS[engine],
            "context": ".",
            "files": scripts,
        },
        rationale=(
            f"Makes {count} logical database{'s' if count != 1 else ''}"
            + (f" and runs {len(scripts)} script(s) of the repository" if scripts else "")
            + " on the managed server, before the first release and when the list changes."
        ),
    )


def shared_parts(topology: Topology) -> list[Component]:
    """What all the containers use together, besides the database and the cache."""
    parts = [
        Component(
            id="names",
            type=ComponentType.SERVICE_CONNECT,
            depends_on=["vpc"],
            config={"containers": sum(w.role != "job" for w in topology.workloads)},
            rationale=(
                "The containers know each other by the names they have in "
                f"{posixpath.basename(topology.sources[-1])}, so no address in the code changes. A "
                "helper beside each one finds a healthy copy and tries another when one is gone."
            ),
        )
    ]
    for bucket in topology.buckets:
        parts.append(
            Component(
                id=f"bucket-{bucket.name}",
                type=ComponentType.BUCKET,
                config={"name": bucket.name, "public": bucket.public},
                rationale=(
                    "Files that the application writes. Its containers may read and write them "
                    "with the role they have, without keys; "
                    + (
                        "visitors read them through CloudFront."
                        if bucket.public
                        else "nobody else can open them."
                    )
                ),
            )
        )
    folders = sorted({v for w in topology.workloads for v in w.volumes})
    if folders:
        parts.append(
            Component(
                id="folders",
                type=ComponentType.EFS,
                depends_on=["vpc"],
                config={"names": folders[:50]},
                rationale=(
                    f"Folders that outlive their containers ({', '.join(folders[:4])}), on an "
                    "encrypted file system that several containers can use at once."
                ),
            )
        )
    return parts


def assumptions(topology: Topology) -> list[Assumption]:
    front = front_of(topology)
    said = [
        (
            f"The containers, what they are told and who calls whom come from "
            f"{', '.join(topology.sources[:3])}.",
            Impact.HIGH,
        )
    ]
    if front is not None:
        said.append(
            (f"Visitors reach {front.name}. Every other container is private.", Impact.HIGH)
            if sum(w.public for w in topology.workloads) == 1
            else (
                f"{front.name} answers the main address; the other public containers get an "
                "address each.",
                Impact.HIGH,
            )
        )
    secrets = [v.name for v in topology.variables if v.secret and v.required]
    if secrets:
        said.append(
            (
                f"You give {len(secrets)} secret value(s), or let CloudPilot make them up: "
                f"{', '.join(secrets[:6])}.",
                Impact.MEDIUM,
            )
        )
    if topology.left_out:
        said.append(
            (
                f"Not part of the deployment: {', '.join(list(topology.left_out)[:8])}.",
                Impact.MEDIUM,
            )
        )
    return [Assumption(statement=text[:500], impact=impact) for text, impact in said]


def risks(topology: Topology) -> list[Finding]:
    stores = [w.name for w in topology.workloads if w.role == "store"]
    if not stores:
        return []
    return [
        Finding(
            code="DATA_IN_A_CONTAINER",
            severity=Severity.WARNING,
            message=(
                f"{', '.join(stores[:6])} lose their data when their container is replaced. Fine "
                "for development; not for data that you need."
            ),
            suggested_action="Answer in the analysis that you have your own, and give its address.",
        )
    ]
