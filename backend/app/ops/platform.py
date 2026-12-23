"""The platform in numbers: what waits, who uses it, which servers answer, what the language models
cost."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, case, func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.deploy.jobs import RUNNING
from app.models import (
    AiCall,
    Architecture,
    AWSAccount,
    Delivery,
    Deployment,
    Environment,
    Project,
    Repository,
    RepositoryAnalysis,
    Server,
    StaffUser,
    Switch,
    Team,
)
from app.models.delivery import OPEN_DELIVERIES
from app.modules.servers.service import ONLINE_FOR
from app.ops.customers import live_deployments
from app.ops.permissions import require
from app.ops.schemas import AiFailure, AiRead, AiUse, Overview, Queue, ServerRow, Step
from app.ops.work import WAITING


def _now() -> datetime:
    return datetime.now(UTC)


def _count(db: Session, *conditions: ColumnElement[bool]) -> int:
    return db.scalar(select(func.count()).where(*conditions)) or 0


# ───────────────────────── overview ─────────────────────────
def _queue(
    db: Session,
    name: str,
    waiting: ColumnElement[bool],
    running: ColumnElement[bool],
    late: ColumnElement[bool],
    since: Any,
) -> Queue:
    n_waiting, n_running, n_stuck, oldest = db.execute(
        select(
            func.count().filter(waiting),
            func.count().filter(running),
            func.count().filter(running & late),
            func.min(since).filter(waiting),
        ).where(waiting | running)
    ).one()
    return Queue(
        name=name,
        waiting=n_waiting,
        running=n_running,
        stuck=n_stuck,
        oldest_waiting_s=int((_now() - oldest).total_seconds()) if oldest else None,
    )


def _queues(db: Session) -> list[Queue]:
    now = _now()
    analysis, deployment = RepositoryAnalysis, Deployment
    worker_late = now - timedelta(seconds=settings.worker_stale_after_s)
    runner_late = now - timedelta(seconds=settings.deploy_runner_stale_after_s)
    return [
        _queue(
            db,
            "Analyses",
            analysis.status == "QUEUED",
            analysis.status == "RUNNING",
            analysis.heartbeat_at < worker_late,
            analysis.created_at,
        ),
        _queue(
            db,
            "Deployments",
            deployment.status.in_(WAITING),
            deployment.status.in_(RUNNING),
            deployment.heartbeat_at < runner_late,
            func.coalesce(deployment.heartbeat_at, deployment.created_at),
        ),
        _queue(
            db,
            "Deliveries",
            Delivery.status.in_(OPEN_DELIVERIES) & (Delivery.next_at <= now),
            Delivery.status.in_(OPEN_DELIVERIES) & (Delivery.next_at > now),
            Delivery.next_at < now - timedelta(minutes=5),
            Delivery.next_at,
        ),
    ]


def _funnel(db: Session) -> list[Step]:
    """How far teams come: each step counts teams that reached it at least once."""

    def teams(query: Any) -> int:
        return db.scalar(select(func.count(func.distinct(query.subquery().c.team_id)))) or 0

    analyzed = (
        select(Project.team_id)
        .join(Repository, Repository.project_id == Project.id)
        .join(RepositoryAnalysis, RepositoryAnalysis.repository_id == Repository.id)
        .where(RepositoryAnalysis.status.in_(["SUCCESS", "BLOCKED"]))
    )
    designed = select(Project.team_id).join(Architecture, Architecture.project_id == Project.id)
    connected = (
        select(AWSAccount.team_id)
        .where(AWSAccount.status == "ACTIVE")
        .union_all(select(Server.team_id).where(Server.status == "ACTIVE"))
    )
    deployed = (
        select(Project.team_id)
        .join(Deployment, Deployment.project_id == Project.id)
        .where(Deployment.status.in_(["SUCCESS", "DESTROYED"]))
    )
    added = select(Project.team_id).join(Repository, Repository.project_id == Project.id)
    return [
        Step(name="Signed up", teams=db.scalar(select(func.count()).select_from(Team)) or 0),
        Step(name="Added a repository", teams=teams(added)),
        Step(name="Got an analysis", teams=teams(analyzed)),
        Step(name="Got a design", teams=teams(designed)),
        Step(name="Connected AWS or a server", teams=teams(connected)),
        Step(name="Deployed", teams=teams(deployed)),
    ]


def overview(db: Session, staff: StaffUser) -> Overview:
    require(staff, "platform")
    now = _now()
    week, day = now - timedelta(days=7), now - timedelta(hours=24)
    live = live_deployments()
    n_live, usd = db.execute(select(func.count(), func.coalesce(func.sum(live.c.usd), 0))).one()
    active = (
        select(func.count(func.distinct(Project.team_id)))
        .join(Repository, Repository.project_id == Project.id)
        .join(RepositoryAnalysis, RepositoryAnalysis.repository_id == Repository.id)
        .where(RepositoryAnalysis.created_at > week)
    )
    seen = Server.last_seen_at > now - ONLINE_FOR
    return Overview(
        teams=db.scalar(select(func.count()).select_from(Team)) or 0,
        new_teams_7_days=_count(db, Team.created_at > week),
        active_teams_7_days=db.scalar(active) or 0,
        live_environments=n_live,
        managed_monthly_usd=round(float(usd), 2),
        deployments_24h=_count(db, Deployment.created_at > day),
        failed_24h=_count(
            db, Deployment.created_at > day, Deployment.status.in_(["FAILED", "TIMED_OUT"])
        ),
        queues=_queues(db),
        servers_online=_count(db, Server.status == "ACTIVE", seen),
        servers_offline=_count(
            db, Server.status == "ACTIVE", ~seen | Server.last_seen_at.is_(None)
        ),
        funnel=_funnel(db),
        switched_off=list(db.scalars(select(Switch.key).where(Switch.on.is_(False)))),
    )


# ───────────────────────── servers ─────────────────────────
def servers(db: Session, staff: StaffUser) -> list[ServerRow]:
    require(staff, "work")
    found = db.execute(
        select(
            Server.id,
            Server.team_id,
            Server.name,
            Server.status,
            Server.last_seen_at,
            Server.agent_version,
            Server.facts["os_name"].as_string(),
            Team.name,
        )
        .join(Team, Team.id == Server.team_id)
        .where(Server.status != "REVOKED")
        .order_by(Server.last_seen_at.desc().nulls_last(), Server.id)
        .limit(500)
    )
    return [
        ServerRow(
            id=id_,
            team_id=team_id,
            team=team,
            name=name,
            status=status,
            online=status == "ACTIVE" and seen is not None and _now() - seen < ONLINE_FOR,
            seen_at=seen,
            agent_version=version,
            system=system,
        )
        for id_, team_id, name, status, seen, version, system, team in found
    ]


# ───────────────────────── language models ─────────────────────────
def _use(db: Session, since: datetime, by: Any = None, limit: int = 20) -> list[AiUse]:
    failed = func.count().filter(AiCall.outcome != "ok")
    # a model without a price makes the sum a lie, so then there is none
    unpriced = func.count().filter(AiCall.cost_usd.is_(None) & (AiCall.output_tokens > 0))
    columns = [
        func.count(),
        failed,
        func.coalesce(func.sum(AiCall.input_tokens), 0),
        func.coalesce(func.sum(AiCall.output_tokens), 0),
        case((unpriced == 0, func.coalesce(func.sum(AiCall.cost_usd), 0))),
        func.avg(AiCall.latency_ms).filter(AiCall.outcome == "ok"),
    ]
    query = select(by if by is not None else func.max("All"), *columns).select_from(AiCall)
    if by is not None:
        query = query.group_by(by).order_by(func.count().desc()).limit(limit)
        query = query.outerjoin(Team, Team.id == AiCall.team_id)
    return [
        AiUse(
            name=name or "—",
            calls=calls,
            failed=n_failed,
            input_tokens=tokens_in,
            output_tokens=tokens_out,
            usd=None if usd is None else round(float(usd), 4),
            average_ms=None if latency is None else int(latency),
        )
        for name, calls, n_failed, tokens_in, tokens_out, usd, latency in db.execute(
            query.where(AiCall.created_at > since)
        )
    ]


def ai(db: Session, staff: StaffUser, days: int) -> AiRead:
    require(staff, "platform")
    since = _now() - timedelta(days=days)
    failures = db.execute(
        select(AiCall.provider, AiCall.outcome, func.count(), func.max(AiCall.created_at))
        .where(AiCall.created_at > since, AiCall.outcome != "ok")
        .group_by(AiCall.provider, AiCall.outcome)
        .order_by(func.count().desc())
    )
    model = func.concat(AiCall.provider, " · ", func.coalesce(AiCall.model, "not reached"))
    return AiRead(
        days=days,
        total=_use(db, since)[0],
        by_model=_use(db, since, model),
        by_task=_use(db, since, AiCall.task),
        by_team=_use(db, since, func.coalesce(Team.name, "No team")),
        failures=[
            AiFailure(provider=provider, outcome=outcome, calls=calls, last_at=at)
            for provider, outcome, calls, at in failures
        ],
    )


# ───────────────────────── readiness ─────────────────────────
def ready(db: Session) -> bool:
    """The database answers and has the tables of this version."""
    return db.scalar(select(func.count()).select_from(Environment)) is not None
