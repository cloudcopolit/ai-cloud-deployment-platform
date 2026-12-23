"""What an agent says about the last minutes, held against what the customer wants to hear about."""

from __future__ import annotations

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.alerts import state
from app.models import Environment, EnvironmentServer, Server
from app.modules.agent.schemas import AppDoing, State
from app.modules.environments.lookup import live_deployment
from app.modules.environments.settings import AlertSettings, merged
from app.servers.plan import app_name

DISK_PERCENT, MEMORY_PERCENT = 85, 95  # of the whole server
# with fewer visitors one error is already many percent
FEWEST_REQUESTS = 20


def take(db: Session, server: Server, now: State) -> None:
    """The caller commits."""
    helps = select(EnvironmentServer.environment_id).where(EnvironmentServer.server_id == server.id)
    environments = db.scalars(
        select(Environment).where(
            or_(Environment.server_id == server.id, Environment.id.in_(helps)),
            Environment.archived_at.is_(None),
        )
    )
    for environment in environments:
        # with several servers each has alerts of its own, or one would close those of the other
        where = "" if environment.server_id == server.id else f" on {server.name}"
        wanted = merged(environment.size, environment.settings, {}).alerts  # type: ignore[arg-type]
        doing = now.apps.get(app_name(environment))
        if not wanted.resources or doing is None or live_deployment(db, environment.id) is None:
            continue
        _application(db, environment, doing, wanted, where)
        full, memory = now.server.disk, now.server.memory
        state.note(
            db,
            environment,
            "STORAGE_LOW",
            f"server{where and f' {server.name}'}",
            wrong=full >= DISK_PERCENT,
            detail=f"{full:.0f}% are used.",
        )
        state.note(
            db,
            environment,
            "MEMORY_HIGH",
            f"server{where and f' {server.name}'}",
            wrong=memory >= MEMORY_PERCENT,
            detail=f"{memory:.0f}% in the last minutes.",
        )


def _application(
    db: Session, environment: Environment, doing: AppDoing, wanted: AlertSettings, where: str
) -> None:
    for name, service in doing.services.items():
        name += where
        down = service.down
        state.note(
            db,
            environment,
            "NOT_RUNNING",
            name,
            wrong=down >= 2,
            detail=f"It was away in {down} of the last 5 minutes.",
        )
        for kind, value, limit in (
            ("CPU_HIGH", service.cpu, wanted.cpu_percent),
            ("MEMORY_HIGH", service.memory, wanted.memory_percent),
        ):
            state.note(
                db,
                environment,
                kind,  # type: ignore[arg-type]
                name,
                wrong=value >= limit,
                detail=f"{value:.0f}% of its share in the last minutes; you set {limit}%.",
            )
    if where:  # visitors come to the main server
        return
    share = 100 * doing.errors / doing.requests if doing.requests >= FEWEST_REQUESTS else 0.0
    state.note(
        db,
        environment,
        "ERRORS_HIGH",
        "site",
        wrong=share >= wanted.errors_percent,
        detail=f"{share:.0f}% of {doing.requests} requests failed; you set "
        f"{wanted.errors_percent}%.",
    )
