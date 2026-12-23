"""Everything that is waiting, running or failed, for all customers, and the two things staff can
do about it: stop it before it changed anything, or have it tried again. Trying a deployment again
only makes its plan again; the customer approves that plan like any other."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, Select, func, select, update
from sqlalchemy.orm import Session, load_only

from app.core.config import settings
from app.core.errors import BadRequest, Conflict, NotFound
from app.deploy.jobs import BEFORE_APPLY, CANCELLABLE, RUNNING
from app.models import (
    AgentRun,
    AgentTask,
    AWSAccount,
    Commit,
    Delivery,
    Deployment,
    DeploymentStep,
    Environment,
    Project,
    Repository,
    RepositoryAnalysis,
    Server,
    StaffUser,
    Team,
    User,
)
from app.models.delivery import OPEN_DELIVERIES
from app.ops.permissions import require
from app.ops.record import record
from app.ops.schemas import WorkKind, WorkRead, WorkRow, WorkState, WorkStep

WAITING = (
    "SOURCE_QUEUED",
    "QUEUED",
    "APPLY_QUEUED",
    "SERVER_QUEUED",
    "VERIFY_QUEUED",
    "DESTROY_QUEUED",
)
FAILED = ("FAILED", "TIMED_OUT", "DESTROY_FAILED")
RETRY_WITHIN = timedelta(days=7)
# steps that change nothing at the customer
HARMLESS = frozenset({"SOURCE", "BUILD", "PLAN", "APPROVAL"})


Query = Select[*tuple[Any, ...]]

# Only these columns are read, and the database gives this process no others (app.ops.grants):
# not the report on a customer's code, the settings of a release, or the output of a build.
ANALYSIS = load_only(
    RepositoryAnalysis.id,
    RepositoryAnalysis.repository_id,
    RepositoryAnalysis.commit_id,
    RepositoryAnalysis.requested_by,
    RepositoryAnalysis.branch_name,
    RepositoryAnalysis.parent_analysis_id,
    RepositoryAnalysis.user_answers,
    RepositoryAnalysis.status,
    RepositoryAnalysis.created_at,
    RepositoryAnalysis.started_at,
    RepositoryAnalysis.completed_at,
    RepositoryAnalysis.heartbeat_at,
    RepositoryAnalysis.attempts,
    RepositoryAnalysis.locked_by,
    RepositoryAnalysis.cancel_requested,
    RepositoryAnalysis.error_code,
    RepositoryAnalysis.error_message,
    raiseload=True,
)
DEPLOYMENT = load_only(
    Deployment.id,
    Deployment.repository_id,
    Deployment.aws_account_id,
    Deployment.server_id,
    Deployment.created_by,
    Deployment.status,
    Deployment.plan_summary,
    Deployment.sessions,
    Deployment.created_at,
    Deployment.started_at,
    Deployment.completed_at,
    Deployment.heartbeat_at,
    Deployment.attempts,
    Deployment.locked_by,
    Deployment.cancel_requested,
    Deployment.replan_at,
    Deployment.error_code,
    Deployment.error_message,
    raiseload=True,
)
STEP = load_only(
    DeploymentStep.id,
    DeploymentStep.step_type,
    DeploymentStep.step_order,
    DeploymentStep.status,
    DeploymentStep.started_at,
    DeploymentStep.completed_at,
    DeploymentStep.error_code,
    DeploymentStep.error_message,
    raiseload=True,
)
TASK = load_only(
    AgentTask.id,
    AgentTask.task_type,
    AgentTask.status,
    AgentTask.started_at,
    AgentTask.completed_at,
    AgentTask.error_code,
    AgentTask.error_message,
    raiseload=True,
)


def _now() -> datetime:
    return datetime.now(UTC)


def _is_stuck(running: bool, heartbeat: datetime | None, after_s: int) -> bool:
    return running and (heartbeat is None or _now() - heartbeat > timedelta(seconds=after_s))


# ───────────────────────── analyses ─────────────────────────
ANALYSIS_STATES: dict[WorkState, tuple[str, ...]] = {
    "waiting": ("QUEUED",),
    "running": ("RUNNING",),
    "failed": ("FAILED", "TIMED_OUT"),
    "done": ("SUCCESS", "BLOCKED", "CANCELLED"),
}


def _state(states: dict[WorkState, tuple[str, ...]], status: str) -> WorkState:
    return next((name for name, statuses in states.items() if status in statuses), "done")


def _analyses(conditions: list[ColumnElement[bool]], state: WorkState | None) -> Query:
    query: Query = (
        select(RepositoryAnalysis, Commit.sha, Project.name, Team)
        .options(ANALYSIS)
        .join(Commit, Commit.id == RepositoryAnalysis.commit_id)
        .join(Repository, Repository.id == RepositoryAnalysis.repository_id)
        .join(Project, Project.id == Repository.project_id)
        .join(Team, Team.id == Project.team_id)
        .where(*conditions)
        .order_by(RepositoryAnalysis.created_at.desc())
    )
    if state is not None:
        query = query.where(RepositoryAnalysis.status.in_(ANALYSIS_STATES[state]))
    return query


def _analysis_row(row: Any) -> WorkRow:
    job, sha, project, team = row
    state = _state(ANALYSIS_STATES, job.status)
    return WorkRow(
        kind="analysis",
        id=job.id,
        team_id=team.id,
        team=team.name,
        project=project,
        environment=None,
        commit=sha[:12],
        status=job.status,
        state=state,
        stuck=_is_stuck(state == "running", job.heartbeat_at, settings.worker_stale_after_s),
        created_at=job.created_at,
        started_at=job.started_at,
        completed_at=job.completed_at,
        attempts=job.attempts,
        process=job.locked_by,
        error_code=job.error_code,
        error=job.error_message,
        can_stop=state in {"waiting", "running"} and not job.cancel_requested,
        can_retry=state == "failed" and _now() - job.created_at < RETRY_WITHIN,
    )


# ───────────────────────── deployments ─────────────────────────
DEPLOYMENT_STATES: dict[WorkState, tuple[str, ...]] = {
    "waiting": WAITING,
    "running": RUNNING,
    "failed": FAILED,
    "done": ("AWAITING_APPROVAL", "BLOCKED", "SUCCESS", "CANCELLED", "DESTROYED"),
}


def _deployments(conditions: list[ColumnElement[bool]], state: WorkState | None) -> Query:
    changed = (
        select(DeploymentStep.id)
        .where(
            DeploymentStep.deployment_id == Deployment.id,
            DeploymentStep.step_type.not_in(HARMLESS),
            DeploymentStep.started_at.is_not(None),
        )
        .exists()
    )
    query: Query = (
        select(Deployment, Commit.sha, Project.name, Team, Environment.name, changed)
        .options(DEPLOYMENT)
        .join(Commit, Commit.id == Deployment.commit_id)
        .join(Environment, Environment.id == Deployment.environment_id)
        .join(Project, Project.id == Deployment.project_id)
        .join(Team, Team.id == Project.team_id)
        .where(*conditions)
        .order_by(Deployment.created_at.desc())
    )
    if state is not None:
        query = query.where(Deployment.status.in_(DEPLOYMENT_STATES[state]))
    return query


def _deployment_row(row: Any) -> WorkRow:
    job, sha, project, team, environment, changed = row
    state = _state(DEPLOYMENT_STATES, job.status)
    stoppable = job.status in BEFORE_APPLY | CANCELLABLE
    return WorkRow(
        kind="deployment",
        id=job.id,
        team_id=team.id,
        team=team.name,
        project=project,
        environment=environment,
        commit=sha[:12],
        status=job.status,
        state=state,
        stuck=_is_stuck(state == "running", job.heartbeat_at, settings.deploy_runner_stale_after_s),
        created_at=job.created_at,
        started_at=job.started_at,
        completed_at=job.completed_at,
        attempts=job.attempts,
        process=job.locked_by,
        error_code=job.error_code,
        error=job.error_message,
        can_stop=stoppable and not changed and not job.cancel_requested,
        can_retry=job.status == "FAILED"
        and not changed
        and job.replan_at is None
        and _now() - job.created_at < RETRY_WITHIN,
    )


# ───────────────────────── deliveries ─────────────────────────
DELIVERY_STATES: dict[WorkState, tuple[str, ...]] = {
    "waiting": (),
    "running": OPEN_DELIVERIES,
    "failed": ("FAILED",),
    "done": ("SUCCESS", "BLOCKED", "SUPERSEDED"),
}


def _deliveries(conditions: list[ColumnElement[bool]], state: WorkState | None) -> Query:
    query: Query = (
        select(Delivery, Commit.sha, Project.name, Team, Environment.name)
        .join(Commit, Commit.id == Delivery.commit_id)
        .join(Environment, Environment.id == Delivery.environment_id)
        .join(Project, Project.id == Environment.project_id)
        .join(Team, Team.id == Project.team_id)
        .where(*conditions)
        .order_by(Delivery.created_at.desc())
    )
    if state is not None:
        query = query.where(Delivery.status.in_(DELIVERY_STATES[state]))
    return query


def _delivery_row(row: Any) -> WorkRow:
    job, sha, project, team, environment = row
    state = _state(DELIVERY_STATES, job.status)
    # its lease ran out and nobody took it since
    late = state == "running" and _now() - job.next_at > timedelta(minutes=5)
    return WorkRow(
        kind="delivery",
        id=job.id,
        team_id=team.id,
        team=team.name,
        project=project,
        environment=environment,
        commit=sha[:12],
        status=job.status,
        state=state,
        stuck=late,
        created_at=job.created_at,
        started_at=job.created_at,
        completed_at=job.completed_at,
        attempts=None,
        process=None,
        error_code=None,
        error=job.reason,
        can_stop=False,
        can_retry=False,
    )


Rows = tuple[
    Callable[[list[ColumnElement[bool]], WorkState | None], Query], Callable[[Any], WorkRow]
]
KINDS: dict[WorkKind, Rows] = {
    "analysis": (_analyses, _analysis_row),
    "deployment": (_deployments, _deployment_row),
    "delivery": (_deliveries, _delivery_row),
}


# ───────────────────────── reading ─────────────────────────
def rows(
    db: Session,
    *,
    kind: WorkKind | None = None,
    state: WorkState | None = None,
    team_id: uuid.UUID | None = None,
    limit: int = 100,
) -> list[WorkRow]:
    """The newest of each kind, together."""
    conditions = [Team.id == team_id] if team_id else []
    found: list[WorkRow] = []
    for name, (query, read_row) in KINDS.items():
        if kind in {None, name}:
            found += map(read_row, db.execute(query(conditions, state).limit(limit)))
    return sorted(found, key=lambda row: row.created_at, reverse=True)[:limit]


def list_work(
    db: Session,
    staff: StaffUser,
    *,
    kind: WorkKind | None,
    state: WorkState | None,
    team_id: uuid.UUID | None,
) -> list[WorkRow]:
    require(staff, "work")
    return rows(db, kind=kind, state=state, team_id=team_id)


def _one(db: Session, kind: WorkKind, id_: uuid.UUID) -> WorkRow:
    ids = {
        "analysis": RepositoryAnalysis.id,
        "deployment": Deployment.id,
        "delivery": Delivery.id,
    }
    query, read_row = KINDS[kind]
    row = db.execute(query([ids[kind] == id_], None)).one_or_none()
    if row is None:
        raise NotFound("There is no such work.")
    return read_row(row)


def _deployment_steps(db: Session, id_: uuid.UUID) -> list[WorkStep]:
    steps = db.scalars(
        select(DeploymentStep)
        .options(STEP)
        .where(DeploymentStep.deployment_id == id_)
        .order_by(DeploymentStep.step_order)
    )
    return [_step(step.step_type, step) for step in steps]


def _analysis_steps(db: Session, id_: uuid.UUID) -> list[WorkStep]:
    tasks = db.scalars(
        select(AgentTask)
        .options(TASK)
        .join(AgentRun, AgentRun.id == AgentTask.agent_run_id)
        .where(AgentRun.analysis_id == id_)
        .order_by(AgentRun.created_at, AgentTask.step_order)
    )
    return [_step(task.task_type, task) for task in tasks]


def _step(name: str, step: DeploymentStep | AgentTask) -> WorkStep:
    return WorkStep(
        name=name,
        status=step.status,
        started_at=step.started_at,
        completed_at=step.completed_at,
        error_code=step.error_code,
        error=step.error_message,
    )


def read(db: Session, staff: StaffUser, kind: WorkKind, id_: uuid.UUID) -> WorkRead:
    require(staff, "work")
    work = _one(db, kind, id_)
    place = plan = None
    sessions: list[str] = []
    if kind == "analysis":
        analysis = db.get_one(RepositoryAnalysis, id_, options=[ANALYSIS])
        repository_id, person_id = analysis.repository_id, analysis.requested_by
        steps = _analysis_steps(db, id_)
    elif kind == "delivery":
        delivery = db.get_one(Delivery, id_)
        repository_id, person_id = delivery.repository_id, delivery.requested_by
        steps = [
            WorkStep(
                name=check["name"],
                status=check["state"].upper(),
                started_at=None,
                completed_at=None,
                error_code=None,
                error=None,
            )
            for check in delivery.checks
        ]
    else:
        deployment = db.get_one(Deployment, id_, options=[DEPLOYMENT])
        repository_id, person_id = deployment.repository_id, deployment.created_by
        steps = _deployment_steps(db, id_)
        account = db.scalar(
            select(AWSAccount.aws_account_id).where(AWSAccount.id == deployment.aws_account_id)
        )
        server = db.scalar(select(Server.name).where(Server.id == deployment.server_id))
        place = f"AWS {account}" if account else server
        summary = deployment.plan_summary or {}
        plan = {key: summary[key] for key in ("add", "change", "destroy") if key in summary}
        sessions = [str(name) for name in deployment.sessions]
    owner, name = db.execute(
        select(Repository.owner, Repository.name).where(Repository.id == repository_id)
    ).one()
    return WorkRead(
        work=work,
        steps=steps,
        repository=f"{owner}/{name}",
        place=place,
        asked_by=db.scalar(
            select(func.coalesce(User.name, User.github_login, User.email)).where(
                User.id == person_id
            )
        ),
        plan=plan or None,
        sessions=sessions,
    )


# ───────────────────────── acting ─────────────────────────
def stop(db: Session, staff: StaffUser, kind: WorkKind, id_: uuid.UUID, reason: str) -> None:
    require(staff, "work.act")
    work = _one(db, kind, id_)
    if not work.can_stop:
        raise Conflict(f"This cannot be stopped: it is {work.status}.")
    # whoever has the job, or looks after waiting ones, ends it with the next look
    table = RepositoryAnalysis if kind == "analysis" else Deployment
    db.execute(update(table).where(table.id == id_).values(cancel_requested=True))
    _note(db, staff, "STOPPED", work, reason)


def retry(db: Session, staff: StaffUser, kind: WorkKind, id_: uuid.UUID, reason: str) -> None:
    require(staff, "work.act")
    work = _one(db, kind, id_)
    if not work.can_retry:
        raise Conflict("This cannot be tried again. Its customer can start it from the project.")
    if kind == "analysis":
        failed = db.get_one(RepositoryAnalysis, id_, options=[ANALYSIS])
        db.add(
            RepositoryAnalysis(
                repository_id=failed.repository_id,
                commit_id=failed.commit_id,
                status="QUEUED",
                requested_by=failed.requested_by,
                branch_name=failed.branch_name,
                parent_analysis_id=failed.parent_analysis_id,
                user_answers=failed.user_answers,
            )
        )
    elif kind == "deployment":
        # the deploy runner makes the plan: this process cannot reach a customer's account
        db.execute(update(Deployment).where(Deployment.id == id_).values(replan_at=_now()))
    else:  # pragma: no cover - can_retry is false for these
        raise BadRequest("A delivery is not tried again; its commit can be delivered again.")
    _note(db, staff, "RETRIED", work, reason)


def _note(db: Session, staff: StaffUser, what: str, work: WorkRow, reason: str) -> None:
    record(
        db,
        staff,
        f"{work.kind.upper()}_{what}",
        work.kind,
        work.id,
        team_id=work.team_id,
        reason=reason,
        details={"project": work.project, "status": work.status},
    )
    db.commit()
