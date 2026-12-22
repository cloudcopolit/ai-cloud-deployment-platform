"""The deploy runner's part for a customer's server: plan, check, sign. It has the only copy of
the signing key and no way to reach a server; the API hands the signed order over when the agent
asks for work (app/servers/progress.py)."""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.deploy import jobs, policy, review
from app.models import Deployment, Environment, Project, Server, ServerWork
from app.modules.environments.lookup import live_deployment
from app.servers import checks, plan, signing
from app.servers.facts import Facts

logger = logging.getLogger("cloudpilot.deploy")
# an order nobody fetched is worth nothing after this
ORDER_TTL = timedelta(hours=1)


@dataclass
class ServerJob(jobs.DeploymentJob):
    server: Server


def plan_of(deployment: Deployment | None, server: Server) -> dict[str, Any] | None:
    if deployment is None or deployment.server_id != server.id:
        return None
    return (deployment.config or {}).get("server_plan")


def _live_plans(db: Session, server: Server, *, but: uuid.UUID) -> list[dict[str, Any]]:
    """What the server's other environments run now."""
    others = db.scalars(
        select(Environment).where(
            Environment.server_id == server.id,
            Environment.id != but,
            Environment.archived_at.is_(None),
        )
    )
    found = (plan_of(live_deployment(db, other.id), server) for other in others)
    return [p for p in found if p is not None]


def run_plan(job: ServerJob) -> None:
    d, config, variables = job.deployment, job.config, job.variables
    if job.stopped():
        return
    job.step("PLAN", "RUNNING")
    if not job.server.facts:
        job.fail("PLAN", "SERVER_UNKNOWN", "The server has not said anything about itself yet.")
        return
    facts = Facts.model_validate(job.server.facts)
    wanted = plan.build_plan(
        app=plan.app_name(job.environment),
        title=f"{job.project.name} / {job.environment.name}",
        release=d.id.hex[:8],
        commit=config["commit_sha"],
        variables=variables,
        recipes=config["recipes"],
        release_commands=config["release_commands"],
        source=config.get("source"),
    )
    before = plan_of(live_deployment(job.db, job.environment.id), job.server)
    others = _live_plans(job.db, job.server, but=job.environment.id)
    changes = plan.changes(
        wanted,
        before,
        has_docker=bool(facts.docker),
        has_proxy=bool(before or others),
    )
    d.plan_hash = plan.fingerprint(plan.canonical(wanted))
    d.plan_summary = plan.summary(changes)
    job.update_config(server_plan=wanted)
    counts = {name: d.plan_summary[name] for name in ("add", "change", "destroy")}
    job.step("PLAN", "SUCCESS", output=counts)
    found = checks.check(
        wanted,
        facts,
        before=before,
        others=others,
        unsealed=[name for name, value in variables["sealed"].items() if not value],
    )
    rows = [{"address": c.address, "type": c.type, "action": c.action} for c in changes]
    review.conclude(job, policy.PlanSummary(**counts, resources=rows), found)


def _order(job: ServerJob, kind: str, **content: Any) -> None:
    """Sign what the server may do now, for this server and this hour only."""
    order_id, expires = uuid.uuid4(), jobs.now() + ORDER_TTL
    body = json.dumps(
        {
            "id": str(order_id),
            "server_id": str(job.server.id),
            "kind": kind,
            "expires_at": int(expires.timestamp()),
            **content,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    job.db.add(
        ServerWork(
            id=order_id,
            server_id=job.server.id,
            deployment_id=job.deployment.id,
            kind=kind,
            body=body,
            signature=signing.sign(body),
            created_at=jobs.now(),  # wall clock: the newest order is the one that counts
            expires_at=expires,
        )
    )
    job.hand_over("SERVER_QUEUED")


def run_apply(job: ServerJob) -> None:
    text = plan.canonical(job.config["server_plan"])
    if plan.fingerprint(text) != job.deployment.plan_hash:
        job.fail(
            "APPLY",
            "PLAN_HASH_MISMATCH",
            "The stored plan does not match the approved one; nothing was sent to the server.",
        )
        return
    if review.use_approval(job) is None:
        return
    job.audit("APPLY_STARTED", server=job.server.name)
    # as text: the agent compares the fingerprint of exactly these characters
    context = str(job.environment.id)
    _order(job, "DEPLOY", plan=text, plan_hash=job.deployment.plan_hash, seal_context=context)


def run_destroy(job: ServerJob) -> None:
    job.audit("DESTROY_STARTED", server=job.server.name)
    if job.server.status == "REVOKED":
        note = "The server was removed from CloudPilot, so nothing on it was touched."
        job.deployment.destroy_check = {"clean": False, "remaining": [note], "kept": []}
        job.step("DESTROY", "SKIPPED", output={"note": note})
        job.finish("DESTROYED")
        job.audit("DESTROYED", untouched=True)
        return
    live = job.config.get("server_plan") or {}
    keep = bool((job.variables.get("database") or {}).get("final_snapshot"))
    _order(
        job,
        "DESTROY",
        app=plan.app_name(job.environment),
        final_backup=keep and bool(live.get("database")),
    )


ACTIONS = {"plan": run_plan, "apply": run_apply, "destroy": run_destroy}


def execute(db: Session, deployment: Deployment, action: str) -> str:
    server = db.get_one(Server, deployment.server_id)
    project = db.get_one(Project, deployment.project_id)
    environment = db.get_one(Environment, deployment.environment_id)
    job = ServerJob(db, deployment, environment, project, action, server)
    try:
        ACTIONS[action](job)
    except Exception as exc:  # truthful state, never a silent RUNNING
        logger.exception("server job failed", extra={"deployment_id": str(deployment.id)})
        db.rollback()
        failed = "DESTROY_FAILED" if action == "destroy" else "FAILED"
        job.finish(failed, error=("RUNNER_ERROR", f"Internal error ({type(exc).__name__})."))
    db.refresh(deployment)
    return deployment.status


def sweep(db: Session) -> int:
    """Orders the server never fetched: nothing happened there, and nothing will."""
    rows = db.scalars(
        select(ServerWork)
        .where(ServerWork.status == "QUEUED", ServerWork.expires_at < jobs.now())
        .with_for_update(skip_locked=True)
    ).all()
    for work in rows:
        work.status = "WITHDRAWN"
        d = db.get_one(Deployment, work.deployment_id)
        if d.status == "SERVER_QUEUED":
            d.status = "DESTROY_FAILED" if work.kind == "DESTROY" else "FAILED"
            d.error_code = "SERVER_DID_NOT_ANSWER"
            d.error_message = "The server did not ask for its work within an hour. Is it running?"
            d.completed_at = jobs.now()
    db.commit()
    return len(rows)
