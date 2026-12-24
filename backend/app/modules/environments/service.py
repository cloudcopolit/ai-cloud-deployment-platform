"""Environments: where they run, their settings and what those cost (ADR-036)."""

from __future__ import annotations

import ipaddress
import uuid
from datetime import UTC, datetime
from typing import Any

from cloudpilot_ai.architecture.presets import Shape, total
from cloudpilot_ai.architecture.pricing import PriceTable, PriceTableMissing, load_prices
from cloudpilot_ai.architecture.web_app import eligibility
from cloudpilot_ai.contracts import AnalysisReport
from fastapi import Request
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.alerts import site as site_checks
from app.alerts import state as alert_state
from app.alerts.kinds import KINDS, Kind
from app.core.errors import BadRequest, Conflict
from app.core.permissions import (
    Permission,
    access_to,
    get_project_for_user,
    needs_second_factor,
)
from app.core.ratelimit import client_ip
from app.deploy import sharing
from app.models import (
    AWSAccount,
    Deployment,
    Environment,
    Project,
    User,
)
from app.modules.environments import place
from app.modules.environments.lookup import (
    account_of,
    addresses_of,
    applied_deployment,
    domain_of,
    environment_for,
    in_progress,
    live_deployment,
    not_a_copy,
    record,
)
from app.modules.environments.schemas import (
    EnvironmentCreateRequest,
    EnvironmentRead,
    EnvironmentUpdateRequest,
    EstimateLine,
    EstimateRead,
    OtherServer,
    ServiceEstimate,
    SizeRead,
)
from app.modules.environments.settings import (
    EnvironmentSettings,
    Size,
    changed_keys,
    defaults,
    merged,
    monthly_lines,
    stoppable_usd,
)
from app.modules.environments.variables import delete_secrets, newest_report
from app.modules.previews.schemas import PullRequest
from app.modules.teams.limits import check_environment
from app.servers import fleet
from app.servers.checks import CACHE_MB, DATABASE_MB

# ───────────────────────── access ─────────────────────────


# ───────────────────────── environments ─────────────────────────


def _read(db: Session, environment: Environment, project: Project, user: User) -> EnvironmentRead:
    live = live_deployment(db, environment.id)
    settings = merged(environment.size, environment.settings, {})  # type: ignore[arg-type]
    # as if it had been saved today: settings that did not exist then have their defaults
    then = (live.config or {}).get("settings") if live else None
    deployed = merged(environment.size, then, {}).model_dump() if then else None  # type: ignore[arg-type]
    others = fleet.others_of(db, environment.id) if environment.server_id else []
    spread_now = set(fleet.other_ids((live.config or {}).get("server_plan"))) if live else set()
    latest = db.scalar(
        select(Deployment)
        .where(Deployment.environment_id == environment.id)
        .order_by(Deployment.created_at.desc(), Deployment.id.desc())
        .limit(1)
    )
    return EnvironmentRead(
        id=environment.id,
        project_id=environment.project_id,
        aws_account_id=environment.aws_account_id,
        server_id=environment.server_id,
        server_port=environment.server_port,
        other_servers=[OtherServer.model_validate(server) for server in others],
        bridge_port=environment.bridge_port,
        name=environment.name,
        size=environment.size,
        settings=settings,
        pending_settings=_pending(environment, deployed, settings)
        + (["other_servers"] if spread_now != {str(server.id) for server in others} else [])
        if deployed
        else [],
        open_alerts=alert_state.open_alerts(db, environment.id),
        has_infrastructure=applied_deployment(db, environment.id) is not None,
        protected=environment.protected,
        restricted=environment.restricted,
        four_eyes=environment.four_eyes,
        second_factor=environment.second_factor,
        assistant_logs=environment.assistant_logs,
        power=environment.power,
        preview_of_id=environment.preview_of_id,
        preview=PullRequest.model_validate(environment.preview) if environment.preview else None,
        expires_at=environment.expires_at,
        permissions=sorted(
            access_to(
                db, user, project.team_id, project_id=project.id, environment=environment
            ).permissions
        ),
        created_at=environment.created_at,
        updated_at=environment.updated_at,
        url=(live.outputs or {}).get("url") if live else None,
        addresses=addresses_of(live),
        lives_with=_name_of(db, sharing.host_of(db, environment.id)),
        guests=[f"{p.name} / {e.name}" for e, p in sharing.guests_of(db, environment.id)],
        live_deployment_id=live.id if live else None,
        latest_deployment_id=latest.id if latest else None,
        latest_deployment_status=latest.status if latest else None,
    )


def _pending(
    environment: Environment, deployed: dict[str, Any], now: EnvironmentSettings
) -> list[str]:
    """What the running release does not have yet. The check from outside starts at once, and so
    does everything about alerts on a server."""
    at_once = "alerts." if environment.server_id is not None else "alerts.site"
    changed = changed_keys(deployed, now.model_dump())
    if not (now.alerts.resources or deployed["alerts"]["resources"]):
        at_once = "alerts."
    return [name for name in changed if not name.startswith(at_once)]


def _watch(db: Session, environment: Environment) -> None:
    """Start and stop what counts at once. The caller commits."""
    wanted = merged(environment.size, environment.settings, {}).alerts  # type: ignore[arg-type]
    site_checks.follow(db, environment, wanted.site)
    if not wanted.resources:
        others: tuple[Kind, ...] = tuple(kind for kind in KINDS if kind != "SITE_DOWN")
        alert_state.close_all(db, environment.id, others)


def _shape(db: Session, project_id: uuid.UUID) -> Shape:
    """What CloudPilot would run for this project's code."""
    report = newest_report(db, project_id)
    if not report:
        return Shape()
    fit = eligibility(AnalysisReport.model_validate(report, strict=False))
    return fit.shape if fit.containers or fit.site else Shape(engine=fit.engine)


def _prices(region: str) -> PriceTable:
    try:
        return load_prices(region)
    except PriceTableMissing:
        raise BadRequest(f"CloudPilot has no prices for {region} yet.") from None


def list_sizes(db: Session, project_id: uuid.UUID, user: User, region: str) -> list[SizeRead]:
    """The sizes to start from, with what each costs for this project in a region."""
    get_project_for_user(db, user, project_id)
    shape, prices = _shape(db, project_id), _prices(region)
    sizes: tuple[Size, ...] = ("development", "staging", "production")
    return [
        SizeRead(
            size=size,
            settings=defaults(size),
            monthly_usd=total(monthly_lines(defaults(size), shape, prices)),
        )
        for size in sizes
    ]


def estimate_settings(
    db: Session, environment_id: uuid.UUID, user: User, change: dict[str, Any]
) -> EstimateRead:
    """What a change of the settings would cost, before it is saved."""
    environment, _ = environment_for(db, environment_id, user)
    shape = _shape(db, environment.project_id)
    settings = EnvironmentSettings.model_validate(
        _validated(environment.size, environment.settings, change)
    )
    services = [
        ServiceEstimate(
            name=name,
            worker=name in shape.single,
            size=settings.size_of(name, worker=name in shape.single, least=shape.least.get(name)),
        )
        for name in shape.containers
        if name not in shape.done
    ]
    parts = {"database": shape.engine, "cache": shape.cache, "site": shape.site}
    if environment.server_id is not None:
        return EstimateRead(
            region=None,
            memory_mb=sum(s.size.memory * s.size.min_tasks for s in services)
            + (DATABASE_MB if shape.engine else 0)
            + (CACHE_MB if shape.cache else 0)
            + (settings.memory if shape.site else 0),
            services=services,
            monthly_usd=0,
            lines=[],
            pricing_as_of=None,
            **parts,
        )
    account = account_of(db, environment)
    prices = _prices(account.default_region if account else "us-east-1")
    lines = monthly_lines(settings, shape, prices)
    host = _shares_with(db, environment, account, settings, shape) if account else None
    if host is not None:  # its load balancer is paid for already
        lines = [line for line in lines if line.part != "balancer"]
    return EstimateRead(
        region=prices.region,
        services=services,
        **parts,
        monthly_usd=total(lines),
        shares_with=_name_of(db, host),
        lines=[
            EstimateLine(part=line.part, monthly_usd=line.monthly_usd, basis=line.basis)
            for line in lines
        ],
        pricing_as_of=prices.pricing_as_of,
    )


def _name_of(db: Session, environment: Environment | None) -> str | None:
    if environment is None:
        return None
    return f"{db.get_one(Project, environment.project_id).name} / {environment.name}"


def _shares_with(
    db: Session,
    environment: Environment,
    account: AWSAccount,
    settings: EnvironmentSettings,
    shape: Shape,
) -> Environment | None:
    """In whose network it lives, or would with these settings."""
    listening = {
        name: {"port": 0, "path": "/", "wired": bool(shape.least)}
        for name in shape.containers
        if name not in shape.single | shape.done
    }
    project = db.get_one(Project, environment.project_id)
    try:
        return sharing.find(db, environment, project, account, settings, listening).host
    except Conflict:  # said when somebody deploys
        return None


def stoppable(db: Session, environment: Environment, *, with_database: bool) -> float:
    """What a month of it costs that would not be paid while it sleeps."""
    account = account_of(db, environment)
    settings = merged(environment.size, environment.settings, {})  # type: ignore[arg-type]
    prices = _prices(account.default_region if account else "us-east-1")
    shape = _shape(db, environment.project_id)
    return stoppable_usd(settings, shape, prices, with_database=with_database)


def list_environments(db: Session, project_id: uuid.UUID, user: User) -> list[EnvironmentRead]:
    project = get_project_for_user(db, user, project_id)
    rows = db.scalars(
        select(Environment)
        .where(
            Environment.project_id == project_id,
            Environment.archived_at.is_(None),
            Environment.preview_of_id.is_(None),
        )
        .order_by(Environment.created_at, Environment.id)
        .limit(100)
    ).all()
    return [_read(db, row, project, user) for row in rows]


def get_environment(db: Session, environment_id: uuid.UUID, user: User) -> EnvironmentRead:
    environment, project = environment_for(db, environment_id, user)
    return _read(db, environment, project, user)


def _validated(size: str, stored: dict[str, Any], change: dict[str, Any]) -> dict[str, Any]:
    try:
        return merged(size, stored, change).model_dump()  # type: ignore[arg-type]
    except ValidationError as exc:
        raise BadRequest(
            "Some settings are not valid.",
            details=[
                {"setting": ".".join(map(str, e["loc"])), "message": e["msg"]} for e in exc.errors()
            ],
        ) from None


def _from_here(data: EnvironmentCreateRequest, request: Request | None) -> dict[str, Any]:
    if not data.only_from_here or request is None:
        return {}
    address = client_ip(request)
    try:
        if ipaddress.ip_address(address).version != 4:
            raise ValueError
    except ValueError:
        raise BadRequest(
            "Only IPv4 addresses can be listed, and you came from another one. Open the "
            "environment to everybody, or list an address in its settings."
        ) from None
    return {"access": "private", "allowed_cidrs": [f"{address}/32"]}


def create_environment(
    db: Session,
    project_id: uuid.UUID,
    user: User,
    data: EnvironmentCreateRequest,
    request: Request | None = None,
) -> EnvironmentRead:
    project = get_project_for_user(db, user, project_id, "environments")
    check_environment(db, project.team_id, project.id, data.size)
    environment = Environment(
        id=uuid.uuid4(),
        project_id=project.id,
        name=data.name,
        size=data.size,
        settings=_validated(data.size, {}, data.settings | _from_here(data, request)),
        protected=data.size == "production",
        created_by=user.id,
    )
    db.add(environment)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise Conflict(
            f"This project already has an environment named {data.name}, or detached one."
        ) from None
    place.move(
        db, environment, project, aws_account_id=data.aws_account_id, server_id=data.server_id
    )
    _watch(db, environment)
    record(db, project, environment, user, request, "ENVIRONMENT_CREATED", {"size": data.size})
    db.commit()
    db.refresh(environment)
    return _read(db, environment, project, user)


def update_environment(
    db: Session,
    environment_id: uuid.UUID,
    user: User,
    data: EnvironmentUpdateRequest,
    request: Request | None = None,
) -> EnvironmentRead:
    # an admin who could lift these alone would be the one person they protect against
    lifted = False in (data.protected, data.four_eyes, data.second_factor)
    needed: Permission = "own" if lifted else "environments"
    environment, project = environment_for(db, environment_id, user, needed)
    not_a_copy(environment)
    if data.second_factor is not None and data.second_factor != environment.second_factor:
        # off: or it would protect nothing. On: or whoever asked for it could not approve
        needs_second_factor(user, f"Changing this for {environment.name}")
    changes: list[str] = []
    moved = place.move(
        db, environment, project, aws_account_id=data.aws_account_id, server_id=data.server_id
    )
    changes += [moved] if moved else []
    if data.other_server_ids is not None and place.spread(
        db, environment, project, data.other_server_ids
    ):
        changes.append("other_servers")
    if data.settings is not None:
        before = merged(environment.size, environment.settings, {}).model_dump()  # type: ignore[arg-type]
        after = _validated(environment.size, environment.settings, data.settings)
        changes += changed_keys(before, after)
        environment.settings = after
        _watch(db, environment)
    for switch in ("protected", "restricted", "four_eyes", "second_factor", "assistant_logs"):
        wanted = getattr(data, switch)
        if wanted is not None and wanted != getattr(environment, switch):
            setattr(environment, switch, wanted)
            changes.append(switch)
    if changes:
        record(db, project, environment, user, request, "ENVIRONMENT_UPDATED", {"changed": changes})
    db.commit()
    db.refresh(environment)
    return _read(db, environment, project, user)


def archive_environment(
    db: Session, environment_id: uuid.UUID, user: User, request: Request | None = None
) -> None:
    """Hide an environment whose infrastructure is gone. History stays."""
    environment, project = environment_for(db, environment_id, user, "environments")
    if db.scalar(
        select(Environment.id)
        .where(Environment.preview_of_id == environment.id, Environment.archived_at.is_(None))
        .limit(1)
    ):
        raise Conflict(
            "Pull requests still have copies of this environment. Turn them off; they are gone a "
            "few minutes later."
        )
    if applied_deployment(db, environment.id) or in_progress(db, environment.id):
        raise Conflict("Destroy the environment's infrastructure before removing it.")
    if domain_of(db, environment.id) is not None:
        raise Conflict("Remove the environment's domain first.")
    if environment.secret_arn:
        delete_secrets(db, environment)
    record(db, project, environment, user, request, "ENVIRONMENT_ARCHIVED", {})
    sharing.leave(db, environment.id)
    put_away(db, environment)
    db.commit()


def put_away(db: Session, environment: Environment, *, name: str | None = None) -> None:
    """Its history stays, and its name is free unless it keeps it. The caller checked that nothing
    of it needs us any more, and commits."""
    site_checks.follow(db, environment, False)
    alert_state.close_all(db, environment.id)
    environment.archived_at = datetime.now(UTC)
    environment.name = name or f"{environment.name[:11]}-{environment.id.hex[:8]}"
