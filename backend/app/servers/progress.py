"""What the API does for an agent: hand over the next signed order, and write down what the
server reports. Reports come from a machine CloudPilot does not control: they can only fill in
steps of the one deployment the server is working on."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, NotFound
from app.deploy.jobs import DeploymentJob, now
from app.deploy.tofu import sanitize
from app.models import (
    Deployment,
    DeploymentStep,
    Environment,
    EnvironmentServer,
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
    how far it came, so a person decides (ADR-008). Servers next to the main one begin after it."""
    look_after_destroying(db, server)
    work = db.scalar(
        select(ServerWork)
        .join(Deployment, Deployment.id == ServerWork.deployment_id)
        .where(
            ServerWork.server_id == server.id,
            ServerWork.status == "QUEUED",
            ServerWork.expires_at > now(),
            or_(ServerWork.role != "OTHER", Deployment.status != "SERVER_QUEUED"),
        )
        .order_by(ServerWork.created_at, ServerWork.id)
        .limit(1)
        .with_for_update(skip_locked=True, of=ServerWork)
    )
    if work is None:
        return None
    deployment = db.get_one(Deployment, work.deployment_id, with_for_update=True)
    expected = {"MAIN": "SERVER_QUEUED", "OTHER": RUNNING[work.kind]}.get(work.role)
    if expected and deployment.status != expected:  # cancelled in the meantime, or it failed
        work.status = "WITHDRAWN"
        db.commit()
        return None
    work.status, work.taken_at = "RUNNING", now()
    if work.role == "MAIN":
        deployment.status = RUNNING[work.kind]
        deployment.locked_by = owner_of(server)
        deployment.heartbeat_at = now()
        # from here on something may exist on the server
        _job(db, deployment).step(FIRST_STEP[work.kind], "RUNNING")
    db.commit()
    return work


def is_working(db: Session, server: Server) -> bool:
    """Something is on its way, so the agent should ask again soon."""
    waits = select(ServerWork.id).where(
        ServerWork.server_id == server.id,
        ServerWork.status == "QUEUED",
        ServerWork.expires_at > now(),
    )
    helps = select(EnvironmentServer.environment_id).where(EnvironmentServer.server_id == server.id)
    planned = (
        select(Environment.id)
        .join(Deployment, Deployment.environment_id == Environment.id)
        .where(
            or_(Environment.server_id == server.id, Environment.id.in_(helps)),
            Deployment.status.in_(BEFORE_ORDER),
        )
    )
    return bool(db.scalar(select(or_(waits.exists(), planned.exists()))))


def running_work(db: Session, server: Server, work_id: uuid.UUID) -> tuple[ServerWork, Deployment]:
    work = db.get(ServerWork, work_id)
    if work is None or work.server_id != server.id:
        raise NotFound("This server has no such work.")
    deployment = db.get_one(Deployment, work.deployment_id)
    # the servers next to the main one come to an end after it
    lost = work.role == "MAIN" and deployment.locked_by != owner_of(server)
    if work.status != "RUNNING" or lost:
        raise Conflict("CloudPilot no longer waits for this work.")
    return work, deployment


def _job(db: Session, deployment: Deployment) -> DeploymentJob:
    environment = db.get_one(Environment, deployment.environment_id)
    project = db.get_one(Project, deployment.project_id)
    return DeploymentJob(db, deployment, environment, project, "server")


def report(db: Session, server: Server, work_id: uuid.UUID, steps: list[StepReport]) -> None:
    """Also with no steps: then it only says that the agent is still at it."""
    work, deployment = running_work(db, server, work_id)
    if work.role != "MAIN":
        for step in steps:
            _note_other(db, work, server, step.status, step.message, step.log)
        db.commit()
        return
    deployment.heartbeat_at = now()
    job = _job(db, deployment)
    for step in steps:
        output: dict[str, Any] = {}
        if step.message and step.status != "FAILED":
            output["note"] = sanitize(step.message)
        if step.log:
            output["log_tail"] = [sanitize(line) for line in step.log]
        if step.step == "SERVERS" and (told := _told(db, deployment.id, "SERVERS")):
            output["servers"] = told
        job.step(
            step.step,
            step.status,
            output=output or None,
            error=("SERVER_STEP_FAILED", sanitize(step.message or "No reason given."))
            if step.status == "FAILED"
            else None,
        )
    db.commit()


# ───────────────────────── servers next to the main one ─────────────────────────
def _told(db: Session, deployment_id: uuid.UUID, step: str) -> dict[str, Any]:
    """What the servers next to the main one said, by their names. Locks the step until the end of
    the transaction: they report at the same time."""
    row = db.scalar(
        select(DeploymentStep)
        .where(DeploymentStep.deployment_id == deployment_id, DeploymentStep.step_type == step)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return dict((row.output_data or {}).get("servers") or {}) if row else {}


def _note_other(
    db: Session,
    work: ServerWork,
    server: Server,
    status: str,
    message: str | None,
    log: Sequence[str] = (),
) -> None:
    """Beside the step of the main server, which alone says how the step went."""
    # taking everything away has steps of its own, and a server that leaves belongs to neither
    step = "DESTROY" if work.kind == "DESTROY" and work.role == "OTHER" else "SERVERS"
    told = _told(db, work.deployment_id, step)
    told[server.name] = {"status": status} | ({"note": sanitize(message)} if message else {})
    if log:
        told[server.name]["log_tail"] = [sanitize(line) for line in log]
    row = db.scalar(
        select(DeploymentStep).where(
            DeploymentStep.deployment_id == work.deployment_id, DeploymentStep.step_type == step
        )
    )
    if row is not None:
        row.output_data = {**(row.output_data or {}), "servers": told}


def addresses(deployment: Deployment) -> dict[str, str]:
    """Where the application answers. It is in the plan; the agent has no say in it."""
    site = deployment.config["server_plan"]["site"]
    if not site["routes"]:
        return {}
    main = site["routes"][-1]
    service = next(
        s for s in deployment.config["server_plan"]["services"] if s["name"] == main["service"]
    )
    path = main["path"].rstrip("/") if main["strip"] else ""
    return {"url": site["url"], "health_url": f"{site['url']}{path}{service['health_path']}"}


def finish(db: Session, server: Server, work_id: uuid.UUID, outcome: Outcome) -> None:
    work, deployment = running_work(db, server, work_id)
    work.status, work.finished_at = ("DONE" if outcome.ok else "FAILED"), now()
    if work.kind == "DESTROY":
        work.said = outcome.model_dump(include={"code", "message", "remaining", "kept"})
    if work.role != "MAIN":
        _note_other(db, work, server, "SUCCESS" if outcome.ok else "FAILED", outcome.message)
        if work.role == "OTHER" and work.kind == "DESTROY":
            _conclude_destroying(db, deployment)
        db.commit()
        return
    job = _job(db, deployment)
    if work.kind == "DESTROY":
        _conclude_destroying(db, deployment)
        db.commit()
    elif not outcome.ok:
        message = sanitize(outcome.message or "The server could not finish.")
        job.finish("FAILED", error=(outcome.code or "SERVER_FAILED", message))
        job.audit("DEPLOYMENT_FAILED", code=outcome.code, server=server.name)
    else:
        _deployed(job, server, outcome)


def _deployed(job: DeploymentJob, server: Server, outcome: Outcome) -> None:
    db, d = job.db, job.deployment
    d.outputs = addresses(d)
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


# ───────────────────────── taking it away ─────────────────────────
# a server that is on asks every few seconds; what it has to remove is gone in a minute
FETCHED_WITHIN, REMOVED_WITHIN = timedelta(minutes=3), timedelta(minutes=15)


def look_after_destroying(db: Session, main: Server) -> None:
    """The main server is done and another one is not: wait for that one, but not for ever. Called
    whenever the main server asks for work, which keeps the job alive meanwhile."""
    deployments = db.scalars(
        select(Deployment)
        .where(Deployment.status == "DESTROYING", Deployment.locked_by == owner_of(main))
        .with_for_update(skip_locked=True)
    ).all()
    for deployment in deployments:
        works = _destroying(db, deployment)
        if not works or works[0].finished_at is None:
            continue
        for work in works:
            limit = REMOVED_WITHIN if work.taken_at else FETCHED_WITHIN
            if work.finished_at is None and (work.taken_at or work.created_at) < now() - limit:
                work.status, work.finished_at = "FAILED", now()
                work.said = {"remaining": ["It did not answer, so everything is still there."]}
        _conclude_destroying(db, deployment)
    if deployments:
        db.commit()


def _destroying(db: Session, deployment: Deployment) -> Sequence[ServerWork]:
    """The orders of the newest try, that of the main server first: it is written first."""
    orders = select(ServerWork).where(
        ServerWork.deployment_id == deployment.id,
        ServerWork.kind == "DESTROY",
        ServerWork.role != "LEAVES",
    )
    main = db.scalar(
        orders.where(ServerWork.role == "MAIN").order_by(ServerWork.created_at.desc()).limit(1)
    )
    if main is None:
        return []
    others = orders.where(ServerWork.role == "OTHER", ServerWork.created_at >= main.created_at)
    return [main, *db.scalars(others.order_by(ServerWork.created_at))]


def _conclude_destroying(db: Session, deployment: Deployment) -> None:
    """When every server has said how it went. The caller commits."""
    works = _destroying(db, deployment)
    deployment.heartbeat_at = now()
    if any(w.finished_at is None for w in works):
        return
    main = works[0]
    remaining, kept, problems = [], [], []
    for work in works:
        said = work.said or {}
        name = "" if work is main else f"{db.get_one(Server, work.server_id).name}: "
        remaining += [f"{name}{thing}" for thing in said.get("remaining", [])]
        kept += [f"{name}{thing}" for thing in said.get("kept", [])]
        if work.status != "DONE":
            problems.append(f"{name}{said.get('message') or 'It could not remove everything.'}")
    clean = not problems
    deployment.destroy_check = {
        "clean": clean,
        "remaining": remaining,
        "kept": kept,
        "checked_at": now().isoformat(),
    }
    job = _job(db, deployment)
    if clean:
        job.finish("DESTROYED")
        job.audit("DESTROYED", kept=kept)
        return
    code = (main.said or {}).get("code") or "DESTROY_FAILED"
    job.finish("DESTROY_FAILED", error=(code, sanitize(" ".join(problems))))
    job.audit("DESTROY_FAILED", remaining=len(remaining))
