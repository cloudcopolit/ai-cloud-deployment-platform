"""What waits and what stands still, told once a minute. An alarm on these numbers, or on their
silence, is how somebody learns that a process is gone."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session

from app.core import metrics
from app.core.config import settings
from app.deploy.jobs import RUNNER_JOBS, RUNNING, WORKER_JOBS
from app.models import Delivery, Deployment, RepositoryAnalysis
from app.models.delivery import OPEN_DELIVERIES

# waiting for one of our processes; a person's decision and a customer's server are not ours
RUNNER_WAITING, WORKER_WAITING = tuple(RUNNER_JOBS), tuple(WORKER_JOBS)
# a customer's server does its own work while the status is APPLYING
RUNNER_RUNNING = ("BUILDING", *(running for _, running in RUNNER_JOBS.values()))
WAITING = (*RUNNER_WAITING, *WORKER_WAITING, "SERVER_QUEUED")


@dataclass(frozen=True)
class QueueState:
    name: str
    waiting: int
    running: int
    stuck: int
    oldest_waiting_s: int


def _now() -> datetime:
    return datetime.now(UTC)


def _state(
    db: Session,
    name: str,
    waiting: ColumnElement[bool],
    running: ColumnElement[bool],
    late: ColumnElement[bool],
    since: Any,
) -> QueueState:
    n_waiting, n_running, n_stuck, oldest = db.execute(
        select(
            func.count().filter(waiting),
            func.count().filter(running),
            func.count().filter(running & late),
            func.min(since).filter(waiting),
        ).where(waiting | running)
    ).one()
    age = int((_now() - oldest).total_seconds()) if oldest else 0
    return QueueState(name, n_waiting, n_running, n_stuck, max(age, 0))


def queues(db: Session) -> list[QueueState]:
    now = _now()
    analysis, deployment = RepositoryAnalysis, Deployment
    worker_late = now - timedelta(seconds=settings.worker_stale_after_s)
    runner_late = now - timedelta(seconds=settings.deploy_runner_stale_after_s)
    is_open = Delivery.status.in_(OPEN_DELIVERIES)
    return [
        _state(
            db,
            "Analyses",
            analysis.status == "QUEUED",
            analysis.status == "RUNNING",
            analysis.heartbeat_at < worker_late,
            analysis.created_at,
        ),
        _state(
            db,
            "Deployments",
            deployment.status.in_(WAITING),
            deployment.status.in_(RUNNING),
            deployment.heartbeat_at < runner_late,
            func.coalesce(deployment.heartbeat_at, deployment.created_at),
        ),
        _state(
            db,
            "Deliveries",
            is_open & (Delivery.next_at <= now),
            is_open & (Delivery.next_at > now),
            Delivery.next_at < now - timedelta(minutes=5),
            Delivery.next_at,
        ),
    ]


def _open_jobs(db: Session) -> dict[str, int]:
    """Jobs that need a process of ours now. How many processes run follows from it."""

    def count(model: type[Deployment | RepositoryAnalysis], *which: ColumnElement[bool]) -> int:
        return db.scalar(select(func.count()).select_from(model).where(*which)) or 0

    at_work = Deployment.status.in_(RUNNER_RUNNING) & Deployment.server_id.is_(None)
    worker_statuses = (*WORKER_WAITING, *(running for _, running in WORKER_JOBS.values()))
    return {
        "runner": count(Deployment, Deployment.status.in_(RUNNER_WAITING) | at_work),
        "worker": count(Deployment, Deployment.status.in_(worker_statuses))
        + count(RepositoryAnalysis, RepositoryAnalysis.status.in_(("QUEUED", "RUNNING"))),
    }


def tell(db: Session) -> None:
    for queue in queues(db):
        metrics.emit(
            {
                "Waiting": (queue.waiting, "Count"),
                "Running": (queue.running, "Count"),
                "Stuck": (queue.stuck, "Count"),
                "OldestWaiting": (queue.oldest_waiting_s, "Seconds"),
            },
            Queue=queue.name,
        )
    for service, count in _open_jobs(db).items():
        metrics.emit({"OpenJobs": (count, "Count")}, Service=service)
