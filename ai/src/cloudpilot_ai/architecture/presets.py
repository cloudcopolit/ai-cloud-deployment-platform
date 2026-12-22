"""Sizes an environment starts from. Every value can be changed by the customer; nothing that
costs more or protects data is hidden: the plan lists it with its price."""

from __future__ import annotations

from dataclasses import dataclass

from cloudpilot_ai.architecture.pricing import PriceTable, monthly

# Fargate accepts only these combinations: CPU units -> memory in MiB.
FARGATE_SIZES: dict[int, tuple[int, ...]] = {
    256: (512, 1024, 2048),
    512: (1024, 2048, 3072, 4096),
    1024: (2048, 3072, 4096, 5120, 6144, 7168, 8192),
    2048: tuple(range(4096, 16385, 1024)),
}
DATABASE_CLASSES = ("db.t4g.micro", "db.t4g.small", "db.t4g.medium", "db.t4g.large", "db.m7g.large")
ENGINE_VERSIONS = {"postgres": "17", "mysql": "8.4"}

NLB_AVERAGE_LCU = 0.2
LOG_GB_PER_MONTH = 1.0
IMAGE_GB = 1.0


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
        monthly_budget_usd=250,
    ),
}


@dataclass(frozen=True)
class Line:
    part: str  # network | edge | service | database | secrets | logs | registry
    monthly_usd: float
    basis: str


def database_price_key(engine: str, instance_class: str, *, multi_az: bool) -> str:
    size = instance_class.removeprefix("db.").replace(".", "_")
    return f"rds_{engine}_{size}_{'multi' if multi_az else 'single'}_hour"


def estimate(preset: Preset, engine: str | None, prices: PriceTable) -> list[Line]:
    """Monthly cost of one environment with the least number of tasks, itemised."""
    p, tasks = prices, preset.min_tasks
    vcpu, gb = preset.cpu / 1024 * tasks, preset.memory / 1024 * tasks
    lines = [
        Line(
            "service",
            monthly(p["fargate_vcpu_hour"], vcpu, hourly=True)
            + monthly(p["fargate_gb_hour"], gb, hourly=True),
            f"{tasks} Fargate task(s): {vcpu:g} vCPU x ${p['fargate_vcpu_hour'].usd}/h + "
            f"{gb:g} GB x ${p['fargate_gb_hour'].usd}/h, 730 h",
        ),
        Line(
            "network",
            monthly(p["public_ipv4_hour"], tasks, hourly=True),
            f"{tasks} public IPv4 address(es), one per task, x ${p['public_ipv4_hour'].usd}/h; "
            "no NAT gateway",
        ),
        Line(
            "balancer",
            monthly(p["nlb_hour"], 1, hourly=True)
            + monthly(p["nlb_lcu_hour"], NLB_AVERAGE_LCU, hourly=True),
            f"1 Network Load Balancer x ${p['nlb_hour'].usd}/h + {NLB_AVERAGE_LCU} capacity "
            f"units x ${p['nlb_lcu_hour'].usd}/h",
        ),
        Line(
            "cdn",
            0.0,
            "CloudFront: the first 1 TB and 10 million requests every month are free",
        ),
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
    secrets = 1
    if engine:
        secrets = 2
        hour = p[database_price_key(engine, preset.database_class, multi_az=preset.multi_az)]
        storage = p["rds_gp3_multi_az_gb_month" if preset.multi_az else "rds_gp3_gb_month"]
        lines.append(
            Line(
                "database",
                monthly(hour, 1, hourly=True) + monthly(storage, preset.storage_gb, hourly=False),
                f"{preset.database_class} {'with a standby' if preset.multi_az else 'single'} x "
                f"${hour.usd}/h, 730 h + {preset.storage_gb} GB x ${storage.usd}/GB-month",
            )
        )
    lines.append(
        Line(
            "secrets",
            monthly(p["secretsmanager_secret_month"], secrets, hourly=False),
            f"{secrets} secret(s) x ${p['secretsmanager_secret_month'].usd}/month",
        )
    )
    return [Line(x.part, round(x.monthly_usd, 2), x.basis) for x in lines]


def total(lines: list[Line]) -> float:
    return round(sum(line.monthly_usd for line in lines), 2)
