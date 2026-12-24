"""Why a design is what it is: what it has to do and where each of these requirements comes from,
which part answers it, and how the ways to run it compare.

Rules, not a model: the same report and plan always give the same reasons. Worked out when somebody
asks, so they fit a design that was edited by hand as well. A part that no requirement asks for is
named, and so is a requirement that no part answers."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Literal

from pydantic import Field

from cloudpilot_ai.architecture.presets import PRESETS, Preset, Shape, estimate, total
from cloudpilot_ai.architecture.pricing import PriceTable
from cloudpilot_ai.architecture.web_app import CACHE_ENV, DATABASE_ENV, shape_of
from cloudpilot_ai.contracts import (
    AnalysisReport,
    ArchitecturePlan,
    ComponentType,
    DataStore,
    DetectedService,
    Evidence,
    ServiceType,
    ShortStr,
    Strict,
)
from cloudpilot_ai.words import counted

SourceKind = Literal["code", "answer", "workload", "rule", "default"]
CriterionId = Literal["price", "availability", "data", "effort", "growth"]


class Requirement(Strict):
    id: ShortStr
    statement: str
    source: SourceKind
    where: list[str] = Field(default_factory=list)  # file:line in the repository
    met_by: list[str] = Field(default_factory=list)  # ids of components
    note: str | None = None  # why nothing answers it


class Criterion(Strict):
    id: CriterionId
    name: ShortStr
    weight: int = Field(ge=0, le=3)
    why: str  # why it weighs that much here


class Score(Strict):
    criterion: CriterionId
    points: int = Field(ge=0, le=5)
    why: str


class Option(Strict):
    id: Literal["aws_small", "aws_production", "aws", "own_server"]
    name: ShortStr
    summary: str
    monthly_usd: float | None  # None: not ours to say
    price_note: str
    scores: list[Score]
    suits: int = Field(ge=0, le=100)  # percent, with the weights above


class LeftOut(Strict):
    name: ShortStr
    reason: str


class DesignReasons(Strict):
    requirements: list[Requirement]
    unasked: list[ShortStr]  # components that no requirement asks for
    criteria: list[Criterion]
    options: list[Option]  # what CloudPilot can deploy today, the best first
    left_out: list[LeftOut]
    pricing_as_of: str | None


# ───────────────────────── what it has to do ─────────────────────────
def _where(evidence: Sequence[Evidence]) -> list[str]:
    places = [f"{e.file_path}:{e.line_start}" if e.line_start else e.file_path for e in evidence]
    return list(dict.fromkeys(places))[:5]


class _Parts:
    """The components of a plan, by what they are."""

    def __init__(self, plan: ArchitecturePlan) -> None:
        self._components = plan.components

    def of(self, *kinds: ComponentType) -> list[str]:
        return [c.id for c in self._components if c.type in kinds]

    def serving(self, service: str) -> list[str]:
        return [c.id for c in self._components if c.serves_service == service]


_STORES = {
    "postgresql": ("PostgreSQL", ComponentType.RDS),
    "mysql": ("MySQL", ComponentType.RDS),
    "mariadb": ("MariaDB", ComponentType.RDS),
    "redis": ("Redis", ComponentType.ELASTICACHE),
    "s3": ("a bucket of files", None),
    "sqlite": ("a SQLite file", None),
    "mongodb": ("MongoDB", None),
    "elasticsearch": ("Elasticsearch", None),
    "rabbitmq": ("RabbitMQ", None),
    "kafka": ("Kafka", None),
    "dynamodb": ("DynamoDB", None),
}
_NO_PART = {
    "sqlite": "The file is lost whenever a copy is replaced. Move to PostgreSQL for data you need.",
    "s3": "Create the bucket yourself and pass its name as a variable.",
}


def _service(service: DetectedService, parts: _Parts, *, site: bool) -> Requirement:
    ways_in = parts.of(ComponentType.CLOUDFRONT, ComponentType.NLB, ComponentType.ALB)
    if site:
        text = f"{service.name} is files that visitors open."
        met_by = [*parts.serving(service.name), *parts.of(ComponentType.CLOUDFRONT)]
    elif service.service_type is ServiceType.WORKER:
        command = service.metadata.get("start_command")
        text = f"{service.name} works in the background" + (f": {command}." if command else ".")
        met_by = parts.serving(service.name)
    else:
        port = f" on port {service.port}" if service.port else ""
        text = f"{service.name} answers HTTP{port}."
        met_by = [*parts.serving(service.name), *ways_in]
    return Requirement(
        id=f"service:{service.name}"[:255],
        statement=text,
        source="code",
        where=_where(service.evidence),
        met_by=met_by if parts.serving(service.name) else [],
        note=None if parts.serving(service.name) else "This design leaves it out.",
    )


def _store(store: DataStore, parts: _Parts) -> Requirement:
    name, kind = _STORES.get(store.engine, (store.engine, None))
    met_by = parts.of(kind) if kind else []
    return Requirement(
        id=f"data:{store.engine}",
        statement=f"The code keeps data in {name}.",
        source="code",
        where=_where(store.evidence) or [store.inferred_from],
        met_by=met_by,
        note=None if met_by else _NO_PART.get(store.engine, "This design has nothing for it."),
    )


def _from_code(report: AnalysisReport, plan: ArchitecturePlan, parts: _Parts) -> list[Requirement]:
    sites = {c.serves_service for c in plan.components if c.type is ComponentType.S3}
    found = [_service(s, parts, site=s.name in sites) for s in report.services]
    found += [_store(store, parts) for store in report.data_stores]
    given = {"PORT", "APP_URL", *DATABASE_ENV, *CACHE_ENV}
    unset = [v for v in report.env_vars if v.required and v.name not in given]
    if unset:
        names = ", ".join(v.name for v in unset[:6]) + (" …" if len(unset) > 6 else "")
        found.append(
            Requirement(
                id="variables",
                statement=f"The code reads {counted(len(unset), 'variable')} you set: {names}.",
                source="code",
                where=sorted({v.referenced_in for v in unset if v.referenced_in})[:5],
                met_by=parts.of(ComponentType.SECRETS_MANAGER),
                note=None
                if parts.of(ComponentType.SECRETS_MANAGER)
                else "They are built into the files, so everybody can read them.",
            )
        )
    commands = {i.service: i.release_command for i in report.dockerfiles} | {
        s.name: s.metadata["release_command"]
        for s in report.services
        if s.metadata.get("release_command")
    }
    for service, command in commands.items():
        if command:
            found.append(
                Requirement(
                    id=f"release:{service}"[:255],
                    statement=f"{service} runs `{command}` before a release.",
                    source="code",
                    where=[],
                    met_by=parts.serving(service),
                )
            )
    return found


def _from_people(
    plan: ArchitecturePlan, answers: Mapping[str, str], parts: _Parts
) -> list[Requirement]:
    services = parts.of(ComponentType.ECS_SERVICE, ComponentType.S3)
    found = [
        Requirement(
            id=f"answer:{key}"[:255],
            statement=f"{key.replace('_', ' ').replace(':', ' of ')}: {value}"[:500],
            source="answer",
            met_by=services,
        )
        for key, value in sorted(answers.items())
    ]
    load = plan.workload_profile
    if load is None:
        return [
            *found,
            Requirement(
                id="load",
                statement="Nobody said how much load to expect, so sizes start small.",
                source="default",
                met_by=services,
            ),
        ]
    return [
        *found,
        Requirement(
            id="load",
            statement=f"{load.expected_users:,} users a day, {load.peak_to_avg_ratio:g} times "
            "the average at the peak.",
            source="workload",
            met_by=services,
        ),
        Requirement(
            id="availability",
            statement=f"Available {load.availability_target:g}% of the time.",
            source="workload",
            met_by=[*parts.of(ComponentType.NLB, ComponentType.ALB), *services],
        ),
    ]


_RULES: list[tuple[str, str, tuple[ComponentType, ...]]] = [
    (
        "https",
        "Every visitor comes over HTTPS.",
        (ComponentType.CLOUDFRONT, ComponentType.ALB),
    ),
    (
        "closed-network",
        "Nothing in the network accepts a connection from the internet.",
        (ComponentType.VPC, ComponentType.NLB),
    ),
    (
        "own-secrets",
        "Secrets stay in your account. CloudPilot keeps their names only.",
        (ComponentType.SECRETS_MANAGER,),
    ),
    (
        "traceable",
        "What runs can be traced to one commit, and the release before can come back.",
        (ComponentType.ECR, ComponentType.S3),
    ),
    (
        "output-kept",
        "What the application prints is kept, for when something fails.",
        (ComponentType.CLOUDWATCH,),
    ),
]


def _from_rules(parts: _Parts) -> list[Requirement]:
    return [
        Requirement(id=f"rule:{id_}", statement=text, source="rule", met_by=parts.of(*kinds))
        for id_, text, kinds in _RULES
        if parts.of(*kinds)
    ]


def requirements(
    report: AnalysisReport, plan: ArchitecturePlan, answers: Mapping[str, str]
) -> list[Requirement]:
    parts = _Parts(plan)
    return [
        *_from_code(report, plan, parts),
        *_from_people(plan, answers, parts),
        *_from_rules(parts),
    ]


# ───────────────────────── the ways to run it ─────────────────────────
PRICE_STEPS = (15, 40, 80, 160, 320)  # USD a month up to which it gets 5, 4, 3, 2, 1 points


def _price_points(usd: float) -> int:
    return next((5 - i for i, most in enumerate(PRICE_STEPS) if usd <= most), 0)


def _criteria(plan: ArchitecturePlan, shape: Shape) -> list[Criterion]:
    load = plan.workload_profile
    strict = load is not None and load.availability_target >= 99.9
    many = load is not None and load.expected_users > 10_000
    found = [
        Criterion(id="price", name="Price", weight=2, why="It counts everywhere."),
        Criterion(
            id="availability",
            name="Stays up",
            weight=3 if strict else 2,
            why=f"You asked for {load.availability_target:g}%." if strict and load else "Usual.",
        ),
    ]
    if shape.engine:
        found.append(
            Criterion(id="data", name="Keeps data safe", weight=3, why="It has a database.")
        )
    found += [
        Criterion(id="effort", name="Little work for you", weight=2, why="Usual."),
        Criterion(
            id="growth",
            name="Room to grow",
            weight=3 if many else 1,
            why=f"{load.expected_users:,} users a day." if many and load else "Small today.",
        ),
    ]
    return found


def _aws_scores(size: Preset, shape: Shape, usd: float) -> list[Score]:
    files_only = not shape.containers
    twice = size.min_tasks > 1
    standby = " The database has a standby." if shape.engine and size.multi_az else ""
    alone = " The database has no standby." if shape.engine and not size.multi_az else ""
    if files_only:
        up = Score(criterion="availability", points=5, why="No server that could stop.")
    elif twice:
        up = Score(
            criterion="availability",
            points=5,
            why=f"{size.min_tasks} copies in two data centres.{standby}",
        )
    else:
        up = Score(
            criterion="availability",
            points=3,
            why=f"One copy; AWS starts another when it stops.{alone}",
        )
    if size.backup_days >= 7:
        data = Score(
            criterion="data",
            points=5,
            why=f"Can go back to any second of the last {size.backup_days} days.",
        )
    elif size.backup_days:
        data = Score(
            criterion="data", points=3, why=f"Backups of {counted(size.backup_days, 'day')}."
        )
    else:
        data = Score(criterion="data", points=1, why="No backups; it ends with the environment.")
    grows = size.max_tasks > size.min_tasks
    if files_only:
        growth = Score(criterion="growth", points=5, why="Any number of visitors.")
    elif grows:
        growth = Score(
            criterion="growth",
            points=5,
            why=f"From {size.min_tasks} to {size.max_tasks} copies with the load, by itself.",
        )
    else:
        growth = Score(criterion="growth", points=2, why="One copy, until you change the size.")
    return [
        Score(criterion="price", points=_price_points(usd), why=f"About ${usd:.0f} a month."),
        up,
        data,
        Score(criterion="effort", points=5, why="AWS looks after machines and updates."),
        growth,
    ]


_SERVER_SCORES = [
    Score(criterion="price", points=5, why="Nothing at AWS. The server is yours."),
    Score(
        criterion="availability",
        points=2,
        why="One machine. What stops is started again; when the machine is down, so is this.",
    ),
    Score(
        criterion="data",
        points=3,
        why="Saved every day and before every release, on the same machine.",
    ),
    Score(
        criterion="effort",
        points=2,
        why="The machine, its updates and its disk are yours. The rest is CloudPilot's.",
    ),
    Score(criterion="growth", points=2, why="As far as the machine goes."),
]


def _suits(scores: Sequence[Score], criteria: Sequence[Criterion]) -> int:
    weights = {c.id: c.weight for c in criteria}
    most = 5 * sum(weights.values())
    got = sum(weights.get(s.criterion, 0) * s.points for s in scores)
    return round(100 * got / most) if most else 0


def _options(
    plan: ArchitecturePlan, shape: Shape, prices: PriceTable, criteria: list[Criterion]
) -> list[Option]:
    counted = {c.id for c in criteria}

    def option(id_: str, name: str, summary: str, usd: float | None, scores: list[Score]) -> Option:
        shown = [s for s in scores if s.criterion in counted]
        note = (
            f"AWS list prices in {plan.region}, light traffic"
            if usd is not None
            else "Whatever your server costs you"
        )
        return Option(
            id=id_,  # type: ignore[arg-type]
            name=name,
            summary=summary,
            monthly_usd=usd,
            price_note=note,
            scores=shown,
            suits=_suits(shown, criteria),
        )

    sizes = (
        [
            ("aws_small", "AWS, small", "development"),
            ("aws_production", "AWS, production", "production"),
        ]
        if shape.containers
        else [("aws", "AWS", "development")]
    )
    found = []
    for id_, name, preset in sizes:
        size = PRESETS[preset]
        usd = total(estimate(size, shape, prices))
        summary = {
            "aws_small": "This design with one copy of everything. For trying out and testing.",
            "aws_production": "This design with two copies, a standby and backups.",
            "aws": "This design: files behind CloudFront.",
        }[id_]
        found.append(option(id_, name, summary, usd, _aws_scores(size, shape, usd)))
    found.append(
        option(
            "own_server",
            "Your own server",
            "The same application in containers on a machine you have, in your building or rented. "
            "The way to go when data must not leave a place AWS is not in.",
            None,
            _SERVER_SCORES,
        )
    )
    return sorted(found, key=lambda o: -o.suits)


def _left_out(report: AnalysisReport, shape: Shape) -> list[LeftOut]:
    if not shape.containers:
        return [
            LeftOut(
                name="A container that serves the files",
                reason="A server to pay for around the clock, for what CloudFront does by itself.",
            )
        ]
    workers = [s.name for s in report.services if s.service_type is ServiceType.WORKER]
    if workers:
        functions = f"{workers[0]} runs all the time, and a function ends after 15 minutes."
    elif shape.engine:
        functions = (
            "Every function would open its own connections to the database, which needs another "
            "part in between. Your code is a server already."
        )
    else:
        functions = "Your code is a server that listens; it would have to be changed."
    many = len(shape.containers)
    return [
        LeftOut(name="AWS Lambda", reason=functions),
        LeftOut(
            name="Kubernetes (Amazon EKS)",
            reason=f"A cluster to pay for and to keep up to date. For {many} "
            f"service{'s' if many > 1 else ''} it adds work and nothing visitors would notice.",
        ),
        LeftOut(
            name="AWS App Runner",
            reason="AWS has taken no new customers for it since April 30, 2026.",
        ),
        LeftOut(
            name="One EC2 machine",
            reason="Then you look after a machine, as with a server of your own. If you want "
            "that, start one and connect it as your server.",
        ),
    ]


def reasons_for(
    report: AnalysisReport,
    plan: ArchitecturePlan,
    prices: PriceTable | None,
    answers: Mapping[str, str] | None = None,
) -> DesignReasons:
    """Without prices for the region, or for a design CloudPilot cannot deploy, there is nothing
    to compare."""
    asked = requirements(report, plan, answers or {})
    answered = {part for requirement in asked for part in requirement.met_by}
    reasons = DesignReasons(
        requirements=asked,
        unasked=[c.id for c in plan.components if c.id not in answered],
        criteria=[],
        options=[],
        left_out=[],
        pricing_as_of=prices.pricing_as_of if prices else None,
    )
    if prices is None or not plan.automated:
        return reasons
    shape = shape_of(plan.components)
    criteria = _criteria(plan, shape)
    compared = {
        "criteria": criteria,
        "options": _options(plan, shape, prices, criteria),
        "left_out": _left_out(report, shape),
    }
    return reasons.model_copy(update=compared)
