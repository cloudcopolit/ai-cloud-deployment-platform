"""Sizes an environment starts from. Every value can be changed by the customer; nothing that
costs more or protects data is hidden: the plan lists it with its price."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Protocol

from cloudpilot_ai.architecture.pricing import PriceTable, monthly
from cloudpilot_ai.words import counted

# Fargate accepts only these combinations: CPU units -> memory in MiB.
FARGATE_SIZES: dict[int, tuple[int, ...]] = {
    256: (512, 1024, 2048),
    512: (1024, 2048, 3072, 4096),
    1024: (2048, 3072, 4096, 5120, 6144, 7168, 8192),
    2048: tuple(range(4096, 16385, 1024)),
}
DATABASE_CLASSES = ("db.t4g.micro", "db.t4g.small", "db.t4g.medium", "db.t4g.large", "db.m7g.large")
ENGINE_VERSIONS = {"postgres": "17", "mysql": "8.4"}
CACHE_NODES = ("cache.t4g.micro", "cache.t4g.small", "cache.t4g.medium", "cache.m7g.large")

NLB_AVERAGE_LCU = 0.2
LOG_GB_PER_MONTH = 1.0
# A standard CloudWatch alarm, for each number it reads; the same in the regions we price.
# https://aws.amazon.com/cloudwatch/pricing/
ALARM_USD = 0.10
IMAGE_GB = 1.0
SITE_GB = 0.5
BUCKET_GB = 5.0
FOLDER_GB = 1.0


@dataclass(frozen=True)
class Preset:
    cpu: int
    memory: int
    min_tasks: int
    max_tasks: int
    database_class: str
    storage_gb: int
    max_storage_gb: int
    multi_az: bool
    backup_days: int
    final_snapshot: bool
    log_days: int
    monthly_budget_usd: float
    cache_node: str = "cache.t4g.micro"
    cache_standby: bool = False


PRESETS: dict[str, Preset] = {
    "development": Preset(
        cpu=256,
        memory=512,
        min_tasks=1,
        max_tasks=1,
        database_class="db.t4g.micro",
        storage_gb=20,
        max_storage_gb=50,
        multi_az=False,
        backup_days=0,
        final_snapshot=False,
        log_days=7,
        monthly_budget_usd=75,
    ),
    "staging": Preset(
        cpu=256,
        memory=512,
        min_tasks=1,
        max_tasks=2,
        database_class="db.t4g.micro",
        storage_gb=20,
        max_storage_gb=50,
        multi_az=False,
        backup_days=1,
        final_snapshot=False,
        log_days=14,
        monthly_budget_usd=100,
    ),
    "production": Preset(
        cpu=512,
        memory=1024,
        min_tasks=2,
        max_tasks=6,
        database_class="db.t4g.small",
        storage_gb=20,
        max_storage_gb=200,
        multi_az=True,
        backup_days=7,
        final_snapshot=True,
        log_days=30,
        monthly_budget_usd=300,
        cache_standby=True,
    ),
}


class ContainerSize(Protocol):
    @property
    def cpu(self) -> int: ...
    @property
    def memory(self) -> int: ...
    @property
    def min_tasks(self) -> int: ...


@dataclass(frozen=True)
class Shape:
    """What an environment runs, whatever its size."""

    containers: tuple[str, ...] = ("app",)
    listening: bool = True  # at least one container answers HTTP
    engine: str | None = None
    cache: bool = False
    site: bool = False
    # one container runs once however large the environment is
    single: frozenset[str] = field(default_factory=frozenset)
    # what a container needs at least, whatever the size: (cpu, memory)
    least: Mapping[str, tuple[int, int]] = field(default_factory=dict)
    done: frozenset[str] = field(default_factory=frozenset)  # it runs for minutes at a release
    buckets: int = 0
    files: bool = False  # a shared file system


@dataclass(frozen=True)
class Room:
    """Processor and memory of one container."""

    cpu: int
    memory: int
    min_tasks: int = 1


def at_least(cpu: int, memory: int, least: tuple[int, int] | None) -> tuple[int, int]:
    """The size, or the next one that Fargate has when the container needs more."""
    if least is None or (cpu >= least[0] and memory >= least[1]):
        return cpu, memory
    cpu, memory = max(cpu, least[0]), max(memory, least[1])
    return next(
        (c, m) for c, sizes in FARGATE_SIZES.items() for m in sizes if c >= cpu and m >= memory
    )


# with more copies than this, one way out for all of them costs less than an address for each
MOST_ADDRESSES = 10


@dataclass(frozen=True)
class Line:
    part: str  # a container's name | network | balancer | cdn | database | cache | secrets | logs…
    monthly_usd: float
    basis: str


def database_price_key(engine: str, instance_class: str, *, multi_az: bool) -> str:
    size = instance_class.removeprefix("db.").replace(".", "_")
    return f"rds_{engine}_{size}_{'multi' if multi_az else 'single'}_hour"


def cache_price_key(node_type: str) -> str:
    return f"elasticache_valkey_{node_type.removeprefix('cache.').replace('.', '_')}_hour"


def estimate(
    preset: Preset,
    shape: Shape,
    prices: PriceTable,
    sizes: Mapping[str, ContainerSize] | None = None,
) -> list[Line]:
    """Monthly cost of one environment with the least number of tasks, itemised. ``sizes`` holds
    the containers that differ from the environment's own size."""
    p, lines, addresses = prices, [], 0
    for name in shape.containers:
        if name in shape.done:
            continue
        own = (sizes or {}).get(name)
        size: ContainerSize = own or Room(
            *at_least(preset.cpu, preset.memory, shape.least.get(name)), preset.min_tasks
        )
        tasks = 1 if own is None and name in shape.single else size.min_tasks
        addresses += tasks
        vcpu, gb = size.cpu / 1024 * tasks, size.memory / 1024 * tasks
        lines.append(
            Line(
                name,
                monthly(p["fargate_vcpu_hour"], vcpu, hourly=True)
                + monthly(p["fargate_gb_hour"], gb, hourly=True),
                f"{counted(tasks, 'copy', 'copies')} on Fargate: "
                f"{vcpu:g} vCPU x ${p['fargate_vcpu_hour'].usd}/h + "
                f"{gb:g} GB x ${p['fargate_gb_hour'].usd}/h, 730 h",
            )
        )
    if addresses > MOST_ADDRESSES:
        lines.append(
            Line(
                "network",
                monthly(p["nat_gateway_hour"], 1, hourly=True)
                + monthly(p["public_ipv4_hour"], 1, hourly=True),
                f"1 NAT gateway x ${p['nat_gateway_hour'].usd}/h for {addresses} copies, and its "
                f"address x ${p['public_ipv4_hour'].usd}/h; each GB through it "
                f"${p['nat_gateway_gb'].usd}",
            )
        )
    elif addresses:
        lines.append(
            Line(
                "network",
                monthly(p["public_ipv4_hour"], addresses, hourly=True),
                f"{counted(addresses, 'public address', 'public addresses')}, one per copy, x "
                f"${p['public_ipv4_hour'].usd}/h; no NAT gateway",
            )
        )
    if shape.listening:
        lines.append(
            Line(
                "balancer",
                monthly(p["nlb_hour"], 1, hourly=True)
                + monthly(p["nlb_lcu_hour"], NLB_AVERAGE_LCU, hourly=True),
                f"1 Network Load Balancer x ${p['nlb_hour'].usd}/h + {NLB_AVERAGE_LCU} capacity "
                f"units x ${p['nlb_lcu_hour'].usd}/h",
            )
        )
    lines.append(
        Line(
            "cdn",
            0.0,
            "CloudFront: the first 1 TB and 10 million requests every month are free",
        )
    )
    if shape.site:
        lines.append(
            Line(
                "site",
                monthly(p["s3_standard_gb_month"], SITE_GB, hourly=False),
                f"{SITE_GB:g} GB of files x ${p['s3_standard_gb_month'].usd}/GB-month",
            )
        )
    if shape.containers:
        lines += [
            Line(
                "logs",
                monthly(p["cloudwatch_logs_ingest_gb"], LOG_GB_PER_MONTH, hourly=False)
                + monthly(p["cloudwatch_logs_storage_gb_month"], LOG_GB_PER_MONTH, hourly=False),
                f"{LOG_GB_PER_MONTH:g} GB of logs a month",
            ),
            Line(
                "registry",
                monthly(p["ecr_storage_gb_month"], IMAGE_GB, hourly=False),
                f"{IMAGE_GB:g} GB of images x ${p['ecr_storage_gb_month'].usd}/GB-month",
            ),
        ]
    if shape.engine:
        lines.append(_database(preset, shape.engine, p))
    if shape.cache:
        node, nodes = p[cache_price_key(preset.cache_node)], 2 if preset.cache_standby else 1
        lines.append(
            Line(
                "cache",
                monthly(node, nodes, hourly=True),
                f"{nodes} x {preset.cache_node} x ${node.usd}/h, 730 h",
            )
        )
    if shape.buckets:
        lines.append(
            Line(
                "files",
                monthly(p["s3_standard_gb_month"], BUCKET_GB * shape.buckets, hourly=False),
                f"{counted(shape.buckets, 'bucket')} with {BUCKET_GB:g} GB x "
                f"${p['s3_standard_gb_month'].usd}/GB-month",
            )
        )
    if shape.files:
        lines.append(
            Line(
                "folders",
                monthly(p["efs_gb_month"], FOLDER_GB, hourly=False),
                f"{FOLDER_GB:g} GB of shared folders x ${p['efs_gb_month'].usd}/GB-month",
            )
        )
    if shape.containers:
        secrets = 2 if shape.engine else 1
        lines.append(
            Line(
                "secrets",
                monthly(p["secretsmanager_secret_month"], secrets, hourly=False),
                f"{counted(secrets, 'secret')} x ${p['secretsmanager_secret_month'].usd}/month",
            )
        )
    return [Line(x.part, round(x.monthly_usd, 2), x.basis) for x in lines]


def _database(preset: Preset, engine: str, p: PriceTable) -> Line:
    hour = p[database_price_key(engine, preset.database_class, multi_az=preset.multi_az)]
    storage = p["rds_gp3_multi_az_gb_month" if preset.multi_az else "rds_gp3_gb_month"]
    return Line(
        "database",
        monthly(hour, 1, hourly=True) + monthly(storage, preset.storage_gb, hourly=False),
        f"{preset.database_class} {'with a standby' if preset.multi_az else 'single'} x "
        f"${hour.usd}/h, 730 h + {preset.storage_gb} GB x ${storage.usd}/GB-month",
    )


def total(lines: list[Line]) -> float:
    return round(sum(line.monthly_usd for line in lines), 2)
