"""What the API does for an agent: hand over the next signed order, and write down what the
server reports. Reports come from a machine CloudPilot does not control: they can only fill in
steps of the one deployment the server is working on."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, NotFound
from app.deploy.jobs import DeploymentJob, now
from app.deploy.tofu import sanitize
from app.models import (
    Deployment,
    Environment,
    InfrastructureResource,
    Project,
    Server,
    ServerWork,
)
from app.models.deployment import IN_PROGRESS
from app.modules.agent.schemas import Outcome, StepReport
from app.servers.names import is_public

# on the way to an order, or to one that this server did not fetch yet
BEFORE_ORDER = tuple(s for s in IN_PROGRESS if s not in {"APPLYING", "DESTROYING"})
RUNNING = {"DEPLOY": "APPLYING", "DESTROY": "DESTROYING"}
FIRST_STEP = {"DEPLOY": "APPLY", "DESTROY": "DESTROY"}


def owner_of(server: Server) -> str:
    return f"server:{server.id}"


def take(db: Session, server: Server) -> ServerWork | None:
    """The oldest order for this server. An order is given out once: after a crash nobody knows
    how far it came, so a person decides (ADR-008)."""
    work = db.scalar(
        select(ServerWork)
        .where(
            ServerWork.server_id == server.id,
            ServerWork.status == "QUEUED",
            ServerWork.expires_at > now(),
        )
        .order_by(ServerWork.created_at, ServerWork.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if work is None:
        return None
    deployment = db.get_one(Deployment, work.deployment_id, with_for_update=True)
    if deployment.status != "SERVER_QUEUED":  # cancelled in the meantime
        work.status = "WITHDRAWN"
        db.commit()
        return None
    work.status, work.taken_at = "RUNNING", now()
    deployment.status = RUNNING[work.kind]
    deployment.locked_by = owner_of(server)
    deployment.heartbeat_at = now()
    # from here on something may exist on the server
    _job(db, deployment).step(FIRST_STEP[work.kind], "RUNNING")
    return work


def is_working(db: Session, server: Server) -> bool:
    """Something is on its way, so the agent should ask again soon."""
    return (
        db.scalar(
            select(Environment.id)
            .join(Deployment, Deployment.environment_id == Environment.id)
            .where(
                Environment.server_id == server.id,
                Deployment.status.in_(BEFORE_ORDER),
            )
            .limit(1)
        )
        is not None
    )


def running_work(db: Session, server: Server, work_id: uuid.UUID) -> tuple[ServerWork, Deployment]:
    work = db.get(ServerWork, work_id)
    if work is None or work.server_id != server.id:
        raise NotFound("This server has no such work.")
    deployment = db.get_one(Deployment, work.deployment_id)
    if work.status != "RUNNING" or deployment.locked_by != owner_of(server):
        raise Conflict("CloudPilot no longer waits for this work.")
    return work, deployment


def _job(db: Session, deployment: Deployment) -> DeploymentJob:
    environment = db.get_one(Environment, deployment.environment_id)
    project = db.get_one(Project, deployment.project_id)
    return DeploymentJob(db, deployment, environment, project, "server")


def report(db: Session, server: Server, work_id: uuid.UUID, steps: list[StepReport]) -> None:
    """Also with no steps: then it only says that the agent is still at it."""
    _, deployment = running_work(db, server, work_id)
    deployment.heartbeat_at = now()
    job = _job(db, deployment)
    for step in steps:
        output: dict[str, Any] = {}
        if step.message and step.status != "FAILED":
            output["note"] = sanitize(step.message)
        if step.log:
            output["log_tail"] = [sanitize(line) for line in step.log]
        job.step(
            step.step,
            step.status,
            output=output or None,
            error=("SERVER_STEP_FAILED", sanitize(step.message or "No reason given."))
            if step.status == "FAILED"
            else None,
        )
    db.commit()


def addresses(deployment: Deployment, server: Server) -> dict[str, str]:
    """Where the application answers. CloudPilot works it out; the agent has no say in it."""
    site = deployment.config["server_plan"]["site"]
    if not site["routes"]:
        return {}
    host = server.public_address or "localhost"
    host = f"[{host}]" if ":" in host else host
    base = f"https://{site['domain']}" if site["domain"] else f"http://{host}:{site['port']}"
    main = site["routes"][-1]
    service = next(
        s for s in deployment.config["server_plan"]["services"] if s["name"] == main["service"]
    )
    path = main["path"].rstrip("/") if main["strip"] else ""
    return {"url": base, "health_url": f"{base}{path}{service['health_path']}"}


def finish(db: Session, server: Server, work_id: uuid.UUID, outcome: Outcome) -> None:
    work, deployment = running_work(db, server, work_id)
    work.status, work.finished_at = ("DONE" if outcome.ok else "FAILED"), now()
    job = _job(db, deployment)
    if work.kind == "DESTROY":
        _destroyed(job, outcome)
    elif not outcome.ok:
        message = sanitize(outcome.message or "The server could not finish.")
        job.finish("FAILED", error=(outcome.code or "SERVER_FAILED", message))
        job.audit("DEPLOYMENT_FAILED", code=outcome.code, server=server.name)
    else:
        _deployed(job, server, outcome)


def _deployed(job: DeploymentJob, server: Server, outcome: Outcome) -> None:
    db, d = job.db, job.deployment
    d.outputs = addresses(d, server)
    for thing in outcome.resources:
        db.add(
            InfrastructureResource(
                deployment_id=d.id,
                resource_type=thing.type,
                resource_name=thing.name,
                aws_resource_id=thing.id,
                region="server",
                status="ACTIVE",
            )
        )
    # like a visitor, from outside; a server without a public address can only check itself
    if d.outputs and is_public(server.public_address):
        job.hand_over("VERIFY_QUEUED")
        return
    job.finish("SUCCESS")
    job.audit("DEPLOYMENT_SUCCEEDED", url=d.outputs.get("url"), checked_by="server")


def _destroyed(job: DeploymentJob, outcome: Outcome) -> None:
    job.deployment.destroy_check = {
        "clean": outcome.ok,
        "remaining": outcome.remaining,
        "kept": outcome.kept,
        "checked_at": now().isoformat(),
    }
    if outcome.ok:
        job.finish("DESTROYED")
        job.audit("DESTROYED", kept=outcome.kept)
        return
    message = sanitize(outcome.message or "The server could not remove everything.")
    job.finish("DESTROY_FAILED", error=(outcome.code or "DESTROY_FAILED", message))
    job.audit("DESTROY_FAILED", remaining=len(outcome.remaining))
