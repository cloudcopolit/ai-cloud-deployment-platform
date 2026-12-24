"""A deployment as a job in PostgreSQL (ADR-008/029/032): claiming, liveness, and one truthful
record of steps. Shared by the deploy runner (AWS, no internet) and the worker (GitHub and the
finished application, no AWS credentials)."""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, and_, or_, select, update
from sqlalchemy.orm import Session, join

from app.alerts.rest import came_to_rest
from app.core import audit, metrics
from app.core.config import settings
from app.core.turns import in_turn
from app.models import Approval, Deployment, DeploymentStep, Environment, Project

# status that waits -> (action, status while it runs)
RUNNER_JOBS = {
    "QUEUED": ("plan", "PLANNING"),
    "APPLY_QUEUED": ("apply", "APPLYING"),
    "DESTROY_QUEUED": ("destroy", "DESTROYING"),
}
WORKER_JOBS = {
    "SOURCE_QUEUED": ("source", "FETCHING_SOURCE"),
    "VERIFY_QUEUED": ("verify", "VERIFYING"),
}
# On a customer's server the image is built there, after the approval
SERVER_STEPS = (
    "SOURCE",
    "PLAN",
    "POLICY_CHECK",
    "APPROVAL",
    "APPLY",
    "BUILD",
    "RELEASE",
    "ROLLOUT",
    # only with servers next to the main one
    "SERVERS",
    "HEALTH_CHECK",
    "DESTROY",
    "VERIFY_CLEAN",
)
RUNNING = ("FETCHING_SOURCE", "BUILDING", "PLANNING", "APPLYING", "VERIFYING", "DESTROYING")
# nothing in AWS changed yet when these stop
BEFORE_APPLY = frozenset({"FETCHING_SOURCE", "BUILDING", "PLANNING"})
# nobody could have avoided these but us; an alarm tells us about each
OUR_FAULT = frozenset({"RUNNER_ERROR", "WORKER_ERROR", "RESULT_MISSING", "PLAN_HASH_MISMATCH"})
SMALL = 4  # things in AWS: a new version of a service replaces one or two
# nobody works on these yet
CANCELLABLE = frozenset(
    {"SOURCE_QUEUED", "QUEUED", "AWAITING_APPROVAL", "APPLY_QUEUED", "SERVER_QUEUED"}
)
STEPS = (
    "SOURCE",
    "BUILD",
    "PLAN",
    "POLICY_CHECK",
    "APPROVAL",
    "APPLY",
    "RELEASE",
    "ROLLOUT",
    "HEALTH_CHECK",
    "DESTROY",
    "VERIFY_CLEAN",
)


def now() -> datetime:
    return datetime.now(UTC)


# ───────────────────────── queue ─────────────────────────
def _short() -> ColumnElement[bool]:
    """A plan with its build, and a release that makes and removes next to nothing."""
    add, replace, destroy = (
        Deployment.plan_summary[kind].as_integer() for kind in ("add", "replace", "destroy")
    )
    small = and_(Deployment.status == "APPLY_QUEUED", add + replace + destroy <= SMALL)
    return or_(Deployment.status == "QUEUED", small)


def claim(
    db: Session, owner: str, jobs: Mapping[str, tuple[str, str]], *, short_only: bool = False
) -> tuple[uuid.UUID, str] | None:
    """Atomically take the waiting job of these kinds whose turn it is. Returns (id, action).
    Whoever takes only short ones does so on top of what a team may have at once."""
    of_team = join(Deployment, Environment).join(Project, Project.id == Deployment.project_id)
    open_ = select(Deployment).select_from(of_team).where(Deployment.status.in_(list(jobs)))
    waiting = in_turn(
        db,
        open_.where(_short()) if short_only else open_,
        work=of_team,
        team=Project.team_id,
        started=Deployment.started_at,
        running=Deployment.status.in_(RUNNING),
        at_once=settings.team_deployments_at_once + short_only,
        # copies for pull requests wait until nothing else does
        first=(Environment.preview_of_id.is_not(None),),
        then=(Deployment.created_at, Deployment.id),
    )
    job = db.scalar(waiting.with_for_update(skip_locked=True, of=Deployment))
    if job is None:
        db.rollback()
        return None
    action, running = jobs[job.status]
    at = now()
    job.status = running
    job.locked_by = owner
    job.attempts = (job.attempts or 0) + 1
    job.started_at = job.started_at or at
    job.heartbeat_at = at
    job.deadline_at = at + timedelta(seconds=settings.deploy_job_timeout_s)
    db.commit()
    return job.id, action


def heartbeat(db: Session, deployment_id: uuid.UUID, owner: str) -> bool:
    row = db.execute(
        update(Deployment)
        .where(
            Deployment.id == deployment_id,
            Deployment.locked_by == owner,
            Deployment.status.in_(RUNNING),
        )
        .values(heartbeat_at=now())
    )
    db.commit()
    return bool(row.rowcount)  # type: ignore[attr-defined]


def sweep(db: Session) -> int:
    """Jobs whose process disappeared end truthfully: after an apply started, infrastructure may
    exist, so they are TIMED_OUT and destroy is offered. An apply is never repeated by itself."""
    stale = now() - timedelta(seconds=settings.deploy_runner_stale_after_s)
    rows = db.scalars(
        select(Deployment)
        .where(Deployment.status.in_(RUNNING), Deployment.heartbeat_at < stale)
        .with_for_update(skip_locked=True)
    ).all()
    for d in rows:
        was = d.status
        d.status = "FAILED" if was in BEFORE_APPLY else "TIMED_OUT"
        d.error_code = "RUNNER_LOST"
        metrics.emit({"OurFault": (1, "Count")}, Service="deployments")
        d.error_message = f"The process stopped responding while {was.lower().replace('_', ' ')}."
        d.completed_at = now()
        d.locked_by = None
        end_running_steps(db, d)
        came_to_rest(db, d)
    unwanted = _unwanted(db)
    for d in unwanted:
        close(db, d, code="CANCELLED", message="Cancelled before anything changed.")
    db.commit()
    return len(rows) + len(unwanted)


def _unwanted(db: Session) -> Sequence[Deployment]:
    """Somebody asked to stop these while nobody worked on them: staff, or a customer in the moment
    a job changed hands."""
    changed = (
        select(DeploymentStep.id)
        .where(
            DeploymentStep.deployment_id == Deployment.id,
            DeploymentStep.step_type.in_(["APPLY", "DESTROY"]),
            DeploymentStep.started_at.is_not(None),
        )
        .exists()
    )
    return db.scalars(
        select(Deployment)
        .where(Deployment.cancel_requested, Deployment.status.in_(CANCELLABLE), ~changed)
        .with_for_update(skip_locked=True)
    ).all()


# ───────────────────────── before AWS changes ─────────────────────────
def revoke_approvals(db: Session, deployment_id: uuid.UUID) -> None:
    db.execute(
        update(Approval)
        .where(Approval.deployment_id == deployment_id, Approval.status == "APPROVED")
        .values(status="SUPERSEDED")
    )


def end_running_steps(db: Session, deployment: Deployment) -> None:
    """A step ends with its deployment: the page must not show work that nobody does any more."""
    db.execute(
        update(DeploymentStep)
        .where(DeploymentStep.deployment_id == deployment.id, DeploymentStep.status == "RUNNING")
        .values(
            status="FAILED",
            completed_at=now(),
            error_code=deployment.error_code,
            error_message=deployment.error_message,
        )
    )


def close(db: Session, deployment: Deployment, *, code: str, message: str) -> None:
    """End a deployment that did not reach AWS. The caller commits."""
    revoke_approvals(db, deployment.id)
    deployment.status = "CANCELLED"
    deployment.error_code, deployment.error_message = code, message
    deployment.completed_at = now()
    deployment.locked_by = None
    for step in db.scalars(
        select(DeploymentStep).where(DeploymentStep.deployment_id == deployment.id)
    ):
        if step.status in {"QUEUED", "RUNNING"}:
            step.status = "SKIPPED"
        step.input_data = None  # may hold an upload address


# ───────────────────────── record ─────────────────────────
@dataclass
class DeploymentJob:
    """Reads and writes one deployment while a job works on it. Every change is committed at
    once, so the page shows what is happening and a crash leaves no lie behind."""

    db: Session
    deployment: Deployment
    environment: Environment
    project: Project
    action: str

    @property
    def config(self) -> dict[str, Any]:
        return dict(self.deployment.config or {})

    @property
    def variables(self) -> dict[str, Any]:
        return dict(self.config.get("variables", {}))

    def update_config(self, **values: Any) -> None:
        self.deployment.config = {**self.config, **values}
        self.db.commit()

    def step(
        self,
        name: str,
        status: str,
        *,
        output: dict[str, Any] | None = None,
        error: tuple[str, str] | None = None,
    ) -> None:
        row = self.db.scalar(
            select(DeploymentStep).where(
                DeploymentStep.deployment_id == self.deployment.id, DeploymentStep.step_type == name
            )
        )
        if row is None:
            return
        at = now()
        if status == "RUNNING":
            row.started_at = row.started_at if row.status == "RUNNING" else at
            row.completed_at = None
            row.error_code = row.error_message = None
        elif status in {"SUCCESS", "FAILED", "SKIPPED"}:
            row.started_at = row.started_at or at
            row.completed_at = at
        row.status = status
        if output is not None:
            row.output_data = output
        if error is not None:
            row.error_code, row.error_message = error[0], error[1][:2000]
        self.db.commit()

    def audit(self, action: str, **details: Any) -> None:
        audit.record(
            self.db,
            team_id=self.project.team_id,
            action=action,
            target_type="deployment",
            target_id=self.deployment.id,
            plan_hash=self.deployment.plan_hash,
            details=details,
        )
        self.db.commit()

    def status(self, value: str) -> None:
        """Move on inside the same job."""
        self.deployment.status = value
        self.db.commit()

    def is_unwanted(self) -> bool:
        """Somebody cancelled while this was running."""
        self.db.refresh(self.deployment, ["cancel_requested"])
        return self.deployment.cancel_requested

    def stopped(self) -> bool:
        """End here if somebody cancelled. Only for the time before AWS changes."""
        if not self.is_unwanted():
            return False
        close(
            self.db,
            self.deployment,
            code="CANCELLED",
            message="Cancelled before anything changed.",
        )
        self.db.commit()
        return True

    def hand_over(self, status: str) -> None:
        """Release the job to the other process."""
        self.deployment.status = status
        self.deployment.locked_by = None
        self.db.commit()

    def finish(self, status: str, *, error: tuple[str, str] | None = None) -> None:
        d = self.deployment
        if error and error[0] in OUR_FAULT:
            metrics.emit({"OurFault": (1, "Count")}, Service="deployments")
        d.status = status
        d.locked_by = None
        d.completed_at = now()
        d.error_code, d.error_message = (error[0], error[1][:2000]) if error else (None, None)
        came_to_rest(self.db, d)
        self.db.commit()

    def fail(
        self, step: str, code: str, message: str, output: dict[str, Any] | None = None
    ) -> None:
        self.step(step, "FAILED", output=output, error=(code, message))
        self.finish("FAILED", error=(code, message))
        self.audit("DEPLOYMENT_FAILED", step=step, code=code)
