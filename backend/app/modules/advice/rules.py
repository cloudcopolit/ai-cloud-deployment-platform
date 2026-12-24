"""Whether an environment is too small, too large, or runs for nobody, from a week of its numbers
(ADR-077). Rules and no model: the same numbers always give the same advice, with the numbers in
its reason. Nothing here reads a database, a cloud or a clock."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Literal

from cloudpilot_ai.architecture.presets import DATABASE_CLASSES, FARGATE_SIZES
from cloudpilot_ai.assistant import Change

from app.modules.environments.schemas import ServiceEstimate
from app.modules.environments.settings import EnvironmentSettings, ServiceSize
from app.modules.observe.schemas import Metrics

Kind = Literal["larger", "smaller", "hours"]

# a weekend and working days, or the quiet days would decide alone
ENOUGH = timedelta(days=3)
BUSY_CPU, BUSY_MEMORY = 70.0, 80.0
# room that stays above the highest peak of the week when something gets smaller
CPU_ROOM, MEMORY_ROOM = 2.0, 1.5
QUIET_SHARE = 0.5


@dataclass(frozen=True)
class Advice:
    key: str
    kind: Kind
    title: str
    why: str
    changes: list[Change] = field(default_factory=list)


@dataclass(frozen=True)
class Week:
    """How high one number was: usually (95% of the time) and at most."""

    usual: float
    most: float
    span: timedelta

    @property
    def is_enough(self) -> bool:
        return self.span >= ENOUGH


def week_of(metrics: Metrics, name: str, of: str) -> Week | None:
    for series in metrics.series:
        if series.name == name and series.of == of and len(series.points) > 1:
            values = sorted(value for _, value in series.points)
            times = [at for at, _ in series.points]
            usual = values[min(len(values) - 1, int(len(values) * 0.95))]
            return Week(usual, values[-1], max(times) - min(times))
    return None


def span_of(metrics: Metrics) -> timedelta:
    spans = [
        series.points[-1][0] - series.points[0][0]
        for series in metrics.series
        if len(series.points) > 1
    ]
    return max(spans, default=timedelta(0))


def _said(what: str, week: Week) -> str:
    most, usual = f"{week.most:.0f}%", f"{week.usual:.0f}%"
    return f"its {what} was at most {most} used, and below {usual} nearly always"


# ───────────────────────── services ─────────────────────────
def _next_up(size: ServiceSize, *, cpu: bool) -> tuple[int, int] | None:
    """The smallest size with more processor, or with more memory."""
    larger = [
        (c, m)
        for c, memories in FARGATE_SIZES.items()
        for m in memories
        if (c > size.cpu and m >= size.memory if cpu else m > size.memory and c >= size.cpu)
    ]
    return min(larger, default=None)


def _smallest_that_holds(size: ServiceSize, cpu: Week, memory: Week) -> tuple[int, int] | None:
    needs_cpu = size.cpu * cpu.most / 100 * CPU_ROOM
    needs_memory = size.memory * memory.most / 100 * MEMORY_ROOM
    fitting = [
        (c, m)
        for c, memories in FARGATE_SIZES.items()
        for m in memories
        if c >= needs_cpu and m >= needs_memory and c <= size.cpu and m <= size.memory
    ]
    best = min(fitting, default=None)
    return best if best is not None and best != (size.cpu, size.memory) else None


def _to(service: str, size: ServiceSize, wanted: tuple[int, int]) -> list[Change]:
    cpu, memory = wanted
    changes = []
    if cpu != size.cpu:
        changes.append(Change(setting="cpu", service=service, to=str(cpu)))
    if memory != size.memory:
        changes.append(Change(setting="memory", service=service, to=str(memory)))
    return changes


def _service(
    name: str, size: ServiceSize, metrics: Metrics, *, worker: bool, billed: bool
) -> Iterator[Advice]:
    cpu, memory = week_of(metrics, "cpu", name), week_of(metrics, "memory", name)
    if memory is not None and memory.is_enough and memory.usual >= BUSY_MEMORY:
        if (wanted := _next_up(size, cpu=False)) is not None:
            yield Advice(
                f"{name}-memory",
                "larger",
                f"Give {name} more memory",
                f"In this week {_said('memory', memory)}. When it is full, the copy is stopped and "
                "started again.",
                _to(name, size, wanted),
            )
        return
    if cpu is None or memory is None or not cpu.is_enough:
        return
    if cpu.usual >= BUSY_CPU:
        if not worker and size.max_tasks > size.min_tasks:
            more = min(50, size.max_tasks + max(1, size.max_tasks // 2))
            yield Advice(
                f"{name}-copies",
                "larger",
                f"Allow {name} more copies",
                f"In this week {_said('processor', cpu)}, with up to {size.max_tasks} copies. More "
                "of them share the load, and cost something only while they run.",
                [Change(setting="copies_max", service=name, to=str(more))],
            )
        elif (wanted := _next_up(size, cpu=True)) is not None:
            yield Advice(
                f"{name}-cpu",
                "larger",
                f"Give {name} a larger processor",
                f"In this week {_said('processor', cpu)}.",
                _to(name, size, wanted),
            )
        return
    # on a server of one's own a smaller limit saves nothing
    wanted_less = _smallest_that_holds(size, cpu, memory) if billed else None
    if wanted_less is not None:
        yield Advice(
            f"{name}-smaller",
            "smaller",
            f"Make {name} smaller",
            f"In this week {_said('processor', cpu)}; {_said('memory', memory)}. The smaller size "
            "still holds twice the highest load.",
            _to(name, size, wanted_less),
        )


# ───────────────────────── the database ─────────────────────────
def _database(
    settings: EnvironmentSettings, metrics: Metrics, *, production: bool
) -> Iterator[Advice]:
    database = settings.database
    at = DATABASE_CLASSES.index(database.instance_class)
    cpu = week_of(metrics, "cpu", "database")
    if cpu is not None and cpu.is_enough:
        if cpu.usual >= BUSY_CPU and at + 1 < len(DATABASE_CLASSES):
            yield Advice(
                "database-larger",
                "larger",
                "Give the database the next size",
                f"In this week {_said('processor', cpu)}. The change restarts it once, for some "
                "minutes.",
                [Change(setting="database_size", to=DATABASE_CLASSES[at + 1])],
            )
        # half the size has half the memory, which no number of AWS shows as "needed"
        elif not production and at > 0 and cpu.most * CPU_ROOM <= 40:
            yield Advice(
                "database-smaller",
                "smaller",
                "Take the next smaller database",
                f"In this week {_said('processor', cpu)}. It gets less memory too, so large "
                "queries can take longer. The change restarts it once.",
                [Change(setting="database_size", to=DATABASE_CLASSES[at - 1])],
            )
    free = next(
        (s for s in metrics.series if s.name == "storage_free" and s.of == "database"), None
    )
    if free is None or not free.points:
        return
    left = free.points[-1][1] / 1024
    if left < database.storage_gb * 0.2 and database.max_storage_gb <= database.storage_gb * 1.1:
        more = min(4000, max(database.storage_gb + 10, database.storage_gb * 3 // 2))
        yield Advice(
            "database-storage",
            "larger",
            "Let the storage of the database grow",
            f"{left:.0f} GB of {database.storage_gb} are free, and it may not grow by itself. A "
            "database without storage stops. Growing costs something only when it happens.",
            [Change(setting="database_storage_max_gb", to=str(more))],
        )


# ───────────────────────── nobody there ─────────────────────────
def _hours(metrics: Metrics) -> Iterator[Advice]:
    requests = next((s for s in metrics.series if s.name == "requests" and s.of == "site"), None)
    if requests is None or len(requests.points) < 2:
        return
    # CloudFront sends no number for an hour without a visit, so what is missing is quiet as well
    span = requests.points[-1][0] - requests.points[0][0]
    if span < ENOUGH:
        return
    hours = span / timedelta(seconds=metrics.step_s) + 1
    used = sum(value > 0 for _, value in requests.points)
    quiet = 1 - used / hours
    if quiet >= QUIET_SHARE:
        yield Advice(
            "hours",
            "hours",
            "Let it sleep when nobody uses it",
            f"Nobody opened it in {quiet:.0%} of the hours of this week. Working hours stop it "
            "outside of the times you choose; the data stays.",
        )


def advise(
    metrics: Metrics,
    settings: EnvironmentSettings,
    services: Iterable[ServiceEstimate],
    *,
    has_database: bool,
    production: bool,
    billed: bool,
    sleeps: bool,
) -> list[Advice]:
    """What to change, the urgent first. ``services``: with the size each has. ``billed``: a
    size costs money, as on AWS. ``sleeps``: it has working hours already."""
    found = [
        advice
        for one in services
        for advice in _service(one.name, one.size, metrics, worker=one.worker, billed=billed)
    ]
    if has_database and billed:
        found += _database(settings, metrics, production=production)
    if billed and not production and not sleeps:
        found += _hours(metrics)
    order: dict[Kind, int] = {"larger": 0, "hours": 1, "smaller": 2}
    return sorted(found, key=lambda advice: order[advice.kind])
