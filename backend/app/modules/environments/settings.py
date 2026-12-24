"""Everything a customer can choose for an environment. The size gives the starting values; each
one can be changed from the UI or the API, and what costs money or removes a protection is only
ever changed by a person (ADR-037)."""

from __future__ import annotations

import ipaddress
from typing import Any, Literal, Self

from cloudpilot_ai.architecture.presets import (
    ALARM_USD,
    CACHE_NODES,
    DATABASE_CLASSES,
    FARGATE_SIZES,
    PRESETS,
    Line,
    Preset,
    Shape,
    at_least,
    database_price_key,
    estimate,
)
from cloudpilot_ai.architecture.pricing import PriceTable, monthly
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Size = Literal["development", "staging", "production"]


class DatabaseSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    instance_class: str
    storage_gb: int = Field(ge=20, le=1000)
    max_storage_gb: int = Field(ge=20, le=4000)
    multi_az: bool
    backup_days: int = Field(ge=0, le=35)
    final_snapshot: bool
    require_tls: bool = False

    @field_validator("instance_class")
    @classmethod
    def _known_class(cls, value: str) -> str:
        if value not in DATABASE_CLASSES:
            raise ValueError(f"Choose one of: {', '.join(DATABASE_CLASSES)}.")
        return value

    @model_validator(mode="after")
    def _storage_can_grow(self) -> Self:
        # RDS wants at least 10% headroom, or no autoscaling at all (the same number)
        if self.max_storage_gb != self.storage_gb and self.max_storage_gb < self.storage_gb * 1.1:
            raise ValueError("The largest storage must be at least 10% above the initial storage.")
        return self


class CacheSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_type: str
    standby: bool

    @field_validator("node_type")
    @classmethod
    def _known_node(cls, value: str) -> str:
        if value not in CACHE_NODES:
            raise ValueError(f"Choose one of: {', '.join(CACHE_NODES)}.")
        return value


class AlertSettings(BaseModel):
    """What to be told about. Nothing, until somebody turns it on."""

    model_config = ConfigDict(extra="forbid")

    # open the application from outside once a minute; counts at once
    site: bool = False
    # processor, memory, storage and errors. On AWS these are alarms in the customer's account,
    # so they come with the next deployment and cost $0.10 a month each
    resources: bool = False
    cpu_percent: int = Field(85, ge=50, le=99)
    memory_percent: int = Field(85, ge=50, le=99)
    errors_percent: int = Field(5, ge=1, le=100)


class ServiceSize(BaseModel):
    """How big one service is and how many copies run."""

    model_config = ConfigDict(extra="forbid")

    cpu: int
    memory: int
    min_tasks: int = Field(ge=1, le=20)
    max_tasks: int = Field(ge=1, le=50)

    @model_validator(mode="after")
    def _sizes(self) -> Self:
        if self.memory not in FARGATE_SIZES.get(self.cpu, ()):
            allowed = "; ".join(f"{c}: {', '.join(map(str, m))}" for c, m in FARGATE_SIZES.items())
            raise ValueError(f"CPU and memory must be a Fargate combination ({allowed}).")
        if self.max_tasks < self.min_tasks:
            raise ValueError("The most tasks cannot be fewer than the least.")
        return self


class EnvironmentSettings(ServiceSize):
    # services that differ from the size above, by the name they have in the design
    services: dict[str, ServiceSize] = Field(default_factory=dict, max_length=60)
    log_days: Literal[1, 3, 5, 7, 14, 30, 60, 90, 180, 365]
    monthly_budget_usd: float = Field(gt=0, le=10_000)
    # who can open the application; private needs at least one address before a deployment
    access: Literal["private", "public"] = "private"
    allowed_cidrs: list[str] = Field(default_factory=list, max_length=20)
    # outbound ports besides 443, for example 587 for mail or 5432 for a database elsewhere
    egress_ports: list[int] = Field(default_factory=list, max_length=10)
    # "shared": it moves in with a development environment of the same AWS account that has room, or
    # lets others in. Decided at the first deployment
    network: Literal["own", "shared"] = "own"
    database: DatabaseSettings
    cache: CacheSettings
    alerts: AlertSettings = Field(default_factory=AlertSettings)
    # on a server of the team: start more copies of a busy service, up to the most, and stop them
    # when it is quiet. On AWS that is always so
    grows: bool = False

    @field_validator("allowed_cidrs")
    @classmethod
    def _ipv4_ranges(cls, values: list[str]) -> list[str]:
        ranges = []
        for value in values:
            network = ipaddress.ip_network(value.strip(), strict=False)
            if network.version != 4 or network.prefixlen < 16:
                raise ValueError("Use IPv4 ranges no wider than /16, for example 203.0.113.7/32.")
            ranges.append(str(network))
        return sorted(set(ranges))

    @field_validator("egress_ports")
    @classmethod
    def _ports(cls, values: list[int]) -> list[int]:
        if any(not 1 <= port <= 65535 for port in values):
            raise ValueError("Ports are between 1 and 65535.")
        return sorted(set(values) - {443})

    def size_of(
        self, service: str, *, worker: bool, least: tuple[int, int] | None = None
    ) -> ServiceSize:
        """A worker runs once unless its own size says more: two schedulers do everything twice.
        ``least`` is what the container needs to run at all, where the design knows it."""
        if service in self.services:
            return self.services[service]
        tasks = (1, 1) if worker else (self.min_tasks, self.max_tasks)
        cpu, memory = at_least(self.cpu, self.memory, least)
        return ServiceSize(cpu=cpu, memory=memory, min_tasks=tasks[0], max_tasks=tasks[1])


def defaults(size: Size) -> EnvironmentSettings:
    preset = PRESETS[size]
    return EnvironmentSettings(
        cpu=preset.cpu,
        memory=preset.memory,
        min_tasks=preset.min_tasks,
        max_tasks=preset.max_tasks,
        log_days=preset.log_days,
        monthly_budget_usd=preset.monthly_budget_usd,
        network="shared" if size == "development" else "own",
        database=DatabaseSettings(
            instance_class=preset.database_class,
            storage_gb=preset.storage_gb,
            max_storage_gb=preset.max_storage_gb,
            multi_az=preset.multi_az,
            backup_days=preset.backup_days,
            final_snapshot=preset.final_snapshot,
        ),
        cache=CacheSettings(node_type=preset.cache_node, standby=preset.cache_standby),
    )


def monthly_lines(settings: EnvironmentSettings, shape: Shape, prices: PriceTable) -> list[Line]:
    """Monthly price of these settings with the least number of tasks, before any plan exists."""
    database = settings.database
    return [
        *estimate(
            Preset(
                cpu=settings.cpu,
                memory=settings.memory,
                min_tasks=settings.min_tasks,
                max_tasks=settings.max_tasks,
                database_class=database.instance_class,
                storage_gb=database.storage_gb,
                max_storage_gb=database.max_storage_gb,
                multi_az=database.multi_az,
                backup_days=database.backup_days,
                final_snapshot=database.final_snapshot,
                log_days=settings.log_days,
                monthly_budget_usd=settings.monthly_budget_usd,
                cache_node=settings.cache.node_type,
                cache_standby=settings.cache.standby,
            ),
            shape,
            prices,
            settings.services,
        ),
        *(_alarms(shape) if settings.alerts.resources else []),
    ]


def stoppable_usd(
    settings: EnvironmentSettings, shape: Shape, prices: PriceTable, *, with_database: bool
) -> float:
    """What is paid by the hour and ends when the environment sleeps: its copies, their addresses
    and the machine of its database. Storage, the load balancer and a cache go on."""
    lines = monthly_lines(settings, shape, prices)
    found = sum(x.monthly_usd for x in lines if x.part in {*shape.containers, "network"})
    if shape.engine and with_database:
        size, twice = settings.database.instance_class, settings.database.multi_az
        hour = prices[database_price_key(shape.engine, size, multi_az=twice)]
        found += monthly(hour, 1, hourly=True)
    return round(found, 2)


def _alarms(shape: Shape) -> list[Line]:
    """As infrastructure/opentofu/modules/alarms makes them. One about errors reads two numbers."""
    numbers = 2 * len(shape.containers) + 2 * bool(shape.engine) + bool(shape.cache) + 2
    usd = round(numbers * ALARM_USD, 2)
    return [Line("alarms", usd, f"{numbers} numbers watched by CloudWatch x ${ALARM_USD:.2f}")]


_PARTS = ("database", "cache", "alerts")


def merged(size: Size, stored: dict[str, Any], change: dict[str, Any]) -> EnvironmentSettings:
    """Stored settings with a partial change on top, validated as a whole."""
    base = defaults(size).model_dump()
    for layer in (stored, change):
        parts = {name: {**base[name], **(layer.get(name) or {})} for name in _PARTS}
        services = {**base["services"], **(layer.get("services") or {})}
        services = {name: size for name, size in services.items() if size is not None}
        base = {**base, **layer, **parts, "services": services}
    return EnvironmentSettings.model_validate(base)


def changed_keys(before: dict[str, Any], after: dict[str, Any], prefix: str = "") -> list[str]:
    """Names of the settings that differ, for the audit log."""
    names = []
    for key, value in after.items():
        old = before.get(key)
        if isinstance(value, dict):
            names += changed_keys(old if isinstance(old, dict) else {}, value, f"{prefix}{key}.")
        elif value != old:
            names.append(f"{prefix}{key}")
    return names
