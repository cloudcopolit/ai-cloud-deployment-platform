"""The deploy runner (ADR-026/029/032): claims one deployment job, acts in the customer's AWS
account, and exits. Compose restarts the container, so every job gets a fresh one.

    python -m app.deploy.runner --once

QUEUED         -> build the image if there is none yet, then plan and check
APPLY_QUEUED   -> apply the approved plan, run the release command, roll out
DESTROY_QUEUED -> destroy, then prove that nothing is left
Every AWS call uses short-lived credentials from AssumeRole with the account's External ID.
"""

from __future__ import annotations

import argparse
import logging
import os
import socket
import sys
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from botocore.exceptions import ClientError
from cloudpilot_ai.architecture.pricing import load_prices
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import SessionLocal
from app.deploy import aws, build, jobs, policy, release, secrets_store, verify
from app.deploy.onboarding import build_project
from app.deploy.tofu import TofuError, Workspace, file_sha256
from app.models import (
    Approval,
    AWSAccount,
    Deployment,
    Environment,
    EnvironmentVariable,
    InfrastructureResource,
    Project,
)

logger = logging.getLogger("cloudpilot.deploy")
SESSION_SECONDS = 7200  # a first apply creates a database and a CloudFront distribution


@dataclass
class Job(jobs.DeploymentJob):
    account: AWSAccount

    @property
    def bucket(self) -> str:
        return self.account.state_bucket or ""

    @property
    def region(self) -> str:
        return str(self.variables.get("region") or self.account.default_region)

    def credentials(self) -> aws.TempCredentials:
        name = f"cp-{self.deployment.id.hex[:8]}-{self.action}-{self.deployment.attempts}"
        creds = aws.assume(
            self.account.role_arn or "",
            external_id=self.account.external_id,
            session_name=name,
            duration_s=SESSION_SECONDS,
        )
        self.deployment.sessions = [
            *(self.deployment.sessions or []),
            {"action": self.action, "session_name": name, "at": jobs.now().isoformat()},
        ]
        self.db.commit()
        return creds

    def workspace(self, creds: aws.TempCredentials) -> Workspace:
        return Workspace(
            stack=self.config["stack"],
            environment_id=str(self.environment.id),
            region=self.region,
            state_bucket=self.bucket,
            variables=self.variables,
            creds=creds,
        )


def _tail(exc: TofuError) -> dict[str, Any]:
    return {"exit_code": exc.code, "log_tail": exc.tail}


def _record_resources(job: Job, ws: Workspace, status: str) -> list[dict[str, str]]:
    found = ws.state_resources()
    job.db.execute(
        delete(InfrastructureResource).where(
            InfrastructureResource.deployment_id == job.deployment.id
        )
    )
    for r in found:
        job.db.add(
            InfrastructureResource(
                deployment_id=job.deployment.id,
                resource_type=r["type"],
                resource_name=r["address"][:255],
                aws_resource_id=r["id"][:255] or None,
                aws_arn=r["arn"] or None,
                region=job.region,
                status=status,
            )
        )
    job.db.commit()
    return found


# ───────────────────────── build ─────────────────────────
def _build_image(job: Job, session: Any) -> bool:
    """Turn the uploaded source into an image in the customer's registry. False = job finished."""
    d, recipe = job.deployment, job.config["recipe"]
    source = job.config.get("source") or {}
    job.status("BUILDING")
    job.step("BUILD", "RUNNING")
    tags = {"cloudpilot:project-id": str(job.project.id), "cloudpilot:managed-by": "cloudpilot"}
    repository = build.repository_name(str(job.project.id))
    uri = build.ensure_repository(session, repository, tags)
    digest = build.image_digest(session, repository, recipe["tag"])
    reused, seconds = digest is not None, 0
    if digest is None:

        def show(progress: build.BuildProgress) -> None:
            job.step(
                "BUILD",
                "RUNNING",
                output={"phase": progress.phase, "log_tail": progress.log},
            )

        try:
            seconds = build.run_build(
                session,
                project=build_project(job.account.id.hex[:8]),
                bucket=job.bucket,
                archive_sha256=source["sha256"],
                deployment_id=str(d.id),
                image=f"{uri}:{recipe['tag']}",
                recipe=recipe,
                report=show,
            )
        except build.BuildFailed as exc:
            job.fail("BUILD", "BUILD_FAILED", str(exc), {"log_tail": exc.log})
            return False
        finally:
            build.delete_source(session, job.bucket, str(d.id))
        digest = build.image_digest(session, repository, recipe["tag"])
        if digest is None:
            job.fail("BUILD", "IMAGE_MISSING", "The build ended without an image in the registry.")
            return False
    d.image_uri = f"{uri}@{digest}"
    job.update_config(variables={**job.variables, "image": d.image_uri})
    job.step(
        "BUILD",
        "SUCCESS",
        output={"image": d.image_uri, "seconds": seconds, "reused": reused},
    )
    job.audit("IMAGE_BUILT", image=d.image_uri, seconds=seconds)
    job.status("PLANNING")
    return True


# ───────────────────────── plan ─────────────────────────
def run_plan(job: Job) -> None:
    d = job.deployment
    creds = job.credentials()
    session = aws.session_for(creds, job.region)
    if d.image_uri is None and not _build_image(job, session):
        return
    job.step("PLAN", "RUNNING")
    secret = job.variables.get("app_secret")
    if secret and not secrets_store.version_exists(session, secret["arn"], secret["version_id"]):
        job.fail(
            "PLAN",
            "SECRET_VERSION_GONE",
            "AWS no longer has the secret values of this release. Deploy the current version "
            "instead of going back to this one.",
        )
        return
    ws = job.workspace(creds)
    try:
        init = ws.init()
        plan_path, result = ws.plan()
        plan_json = ws.show_json(plan_path)
        plan_hash = file_sha256(plan_path)
        aws.client(session, "s3").upload_file(
            str(plan_path),
            job.bucket,
            ws.plan_key(plan_hash),
            ExtraArgs={"ServerSideEncryption": "AES256"},
        )
    except TofuError as exc:
        job.fail("PLAN", "PLAN_FAILED", f"{exc}; see the plan step's log.", _tail(exc))
        return
    finally:
        ws.cleanup()

    summary = policy.summarize(plan_json)
    cost = policy.plan_cost(plan_json, load_prices(job.region))
    budget = min(float(job.config["monthly_budget_usd"]), settings.deploy_monthly_cost_cap_usd)
    checks = policy.check_plan(
        plan_json,
        region=job.region,
        environment_id=str(job.environment.id),
        private=bool(job.variables.get("allowed_cidrs")),
        cost=cost,
        monthly_budget=budget,
    )
    d.plan_hash = plan_hash
    d.plan_summary = {
        "add": summary.add,
        "change": summary.change,
        "destroy": summary.destroy,
        "resources": summary.resources,
        "tofu_version": plan_json.get("terraform_version"),
        "plan_key": ws.plan_key(plan_hash),
    }
    d.cost_estimate = cost
    d.policy_results = policy.checks_json(checks)
    job.db.commit()
    job.step(
        "PLAN",
        "SUCCESS",
        output={
            "add": summary.add,
            "change": summary.change,
            "destroy": summary.destroy,
            "log_tail": result.tail[-25:] or init.tail[-10:],
        },
    )
    failed = [c for c in checks if not c.passed]
    job.step(
        "POLICY_CHECK",
        "FAILED" if failed else "SUCCESS",
        output={"checks": policy.checks_json(checks)},
        error=("POLICY_VIOLATION", "; ".join(c.message for c in failed)) if failed else None,
    )
    for old in job.db.scalars(
        select(Approval).where(Approval.deployment_id == d.id, Approval.status == "APPROVED")
    ):
        old.status = "SUPERSEDED"  # a new plan voids approvals of older plans (ADR-029)
    if failed:
        job.finish(
            "BLOCKED",
            error=("POLICY_VIOLATION", "The plan breaks a rule; it cannot be approved."),
        )
        job.audit("PLAN_BLOCKED", failed=[c.id for c in failed], monthly_cost=cost["monthly_total"])
    else:
        job.finish("AWAITING_APPROVAL")
        job.audit("PLAN_CREATED", add=summary.add, monthly_cost=cost["monthly_total"])


# ───────────────────────── apply ─────────────────────────
def _valid_approval(job: Job) -> Approval | None:
    approval = job.db.scalar(
        select(Approval)
        .where(Approval.deployment_id == job.deployment.id, Approval.status == "APPROVED")
        .order_by(Approval.decided_at.desc())
        .limit(1)
    )
    if (
        approval is None
        or approval.consumed_at is not None
        or approval.plan_hash != job.deployment.plan_hash
        or (approval.expires_at is not None and approval.expires_at < jobs.now())
    ):
        return None
    return approval


def run_apply(job: Job) -> None:
    approval = _valid_approval(job)
    if approval is None:  # fail closed (ADR-029)
        job.fail(
            "APPROVAL", "APPROVAL_INVALID", "No valid, unexpired approval for this exact plan."
        )
        return
    approval.status = "CONSUMED"
    approval.consumed_at = jobs.now()
    job.db.commit()
    job.step("APPLY", "RUNNING")
    job.audit("APPLY_STARTED")
    creds = job.credentials()
    session = aws.session_for(creds, job.region)
    if not _apply_infrastructure(job, creds, session):
        return
    if _run_release_command(job, session) and _roll_out(job, session):
        # the worker looks at the application from the outside, without AWS credentials
        job.hand_over("VERIFY_QUEUED")


def _apply_infrastructure(job: Job, creds: aws.TempCredentials, session: Any) -> bool:
    d = job.deployment
    ws = job.workspace(creds)
    try:
        ws.init()
        local = ws.workdir / "approved.tfplan"
        aws.client(session, "s3").download_file(
            job.bucket, ws.plan_key(d.plan_hash or ""), str(local)
        )
        actual = file_sha256(local)
        if actual != d.plan_hash:
            job.fail(
                "APPLY",
                "PLAN_HASH_MISMATCH",
                "The stored plan does not match the approved one; nothing was applied.",
                {"actual_hash": actual},
            )
            return False
        try:
            result = ws.apply(local)
        except TofuError as exc:
            found = _record_resources(job, ws, "FAILED")
            job.fail(
                "APPLY",
                "APPLY_FAILED",
                f"{exc}. {len(found)} resource(s) exist in AWS. Deploy again to continue, or "
                "destroy the environment.",
                {**_tail(exc), "resources_created": len(found)},
            )
            return False
        d.outputs = ws.outputs()
        found = _record_resources(job, ws, "ACTIVE")
    finally:
        ws.cleanup()
    job.step("APPLY", "SUCCESS", output={"log_tail": result.tail[-20:], "resources": len(found)})
    job.audit("APPLY_SUCCEEDED", resources=len(found))
    return True


def _run_release_command(job: Job, session: Any) -> bool:
    secret = job.variables.get("app_secret")
    if secret:
        secrets_store.keep_version(session, secret["arn"], secret["version_id"])
    command = job.config.get("release_command")
    if not command:
        job.step("RELEASE", "SKIPPED")
        return True
    job.step("RELEASE", "RUNNING", output={"command": command})
    result = release.run_command(session, job.deployment.outputs or {}, command)
    output = {"command": command, "exit_code": result.exit_code, "log_tail": result.log}
    if not result.ok:
        job.fail(
            "RELEASE",
            "RELEASE_COMMAND_FAILED",
            f"'{command}' did not succeed. {result.reason} The previous release keeps running.",
            output,
        )
        return False
    job.step("RELEASE", "SUCCESS", output=output)
    return True


def _roll_out(job: Job, session: Any) -> bool:
    job.step("ROLLOUT", "RUNNING")
    result = release.roll_out(
        session,
        job.deployment.outputs or {},
        min_tasks=int(job.variables["min_tasks"]),
        max_tasks=int(job.variables["max_tasks"]),
    )
    output = {
        "running": result.running,
        "rolled_back": result.rolled_back,
        "log_tail": result.log,
    }
    if not result.ok:
        job.fail(
            "ROLLOUT",
            "ROLLOUT_FAILED",
            f"The new release never became healthy. {result.reason} "
            + (
                "The previous release is serving again."
                if result.rolled_back
                else "No release is running."
            ),
            output,
        )
        return False
    job.step("ROLLOUT", "SUCCESS", output=output)
    return True


# ───────────────────────── destroy ─────────────────────────
def run_destroy(job: Job) -> None:
    d = job.deployment
    job.step("DESTROY", "RUNNING")
    job.audit("DESTROY_STARTED")
    creds = job.credentials()
    ws = job.workspace(creds)
    session = aws.session_for(creds, job.region)
    try:
        ws.init()
        try:
            result = ws.destroy()
        except TofuError as exc:
            left = _record_resources(job, ws, "ACTIVE")
            message = f"{exc}. {len(left)} resource(s) remain; retry destroy."
            job.step(
                "DESTROY",
                "FAILED",
                output={**_tail(exc), "remaining_in_state": len(left)},
                error=("DESTROY_FAILED", message),
            )
            job.finish("DESTROY_FAILED", error=("DESTROY_FAILED", message))
            job.audit("DESTROY_FAILED", remaining_in_state=len(left))
            return
        left = ws.state_resources()
    finally:
        ws.cleanup()
    _forget_secrets(job, session)
    job.step(
        "DESTROY",
        "SUCCESS",
        output={"log_tail": result.tail[-15:], "remaining_in_state": len(left)},
    )
    job.step("VERIFY_CLEAN", "RUNNING")
    family = (d.outputs or {}).get("task_family") or f"{job.variables.get('name_prefix')}-app"
    check = verify.verify_destroyed(session, str(job.environment.id), task_family=family)
    d.destroy_check = {
        **check.json(),
        "remaining_in_state": len(left),
        "checked_at": jobs.now().isoformat(),
    }
    clean = check.clean and not left
    if clean:
        for row in job.db.scalars(
            select(InfrastructureResource).where(InfrastructureResource.deployment_id == d.id)
        ):
            row.status = "DESTROYED"
    job.db.commit()
    if clean:
        job.step("VERIFY_CLEAN", "SUCCESS", output=d.destroy_check)
        job.finish("DESTROYED")
        job.audit("DESTROYED", kept=check.kept, indexed_but_gone=len(check.indexed_but_gone))
        return
    message = f"{len(check.remaining)} tagged resource(s) still exist; retry destroy."
    job.step(
        "VERIFY_CLEAN",
        "FAILED",
        output=d.destroy_check,
        error=("RESOURCES_REMAIN", ", ".join(check.remaining)[:1500]),
    )
    job.finish("DESTROY_FAILED", error=("RESOURCES_REMAIN", message))
    job.audit("DESTROY_FAILED", tagged_remaining=len(check.remaining))


def _forget_secrets(job: Job, session: Any) -> None:
    """The values go with the environment; names of plain variables stay for a later deployment."""
    if job.environment.secret_arn is None:
        return
    secrets_store.delete(session, str(job.environment.id))
    job.environment.secret_arn = job.environment.secret_version_id = None
    job.db.execute(
        delete(EnvironmentVariable).where(
            EnvironmentVariable.environment_id == job.environment.id,
            EnvironmentVariable.kind == "secret",
        )
    )
    job.db.commit()


ACTIONS: dict[str, Callable[[Job], None]] = {
    "plan": run_plan,
    "apply": run_apply,
    "destroy": run_destroy,
}


# ───────────────────────── loop ─────────────────────────
def execute(db: Session, deployment_id: uuid.UUID, action: str) -> str:
    deployment = db.get(Deployment, deployment_id)
    assert deployment is not None  # noqa: S101 - claimed just before
    account = db.get(AWSAccount, deployment.aws_account_id)
    project = db.get(Project, deployment.project_id)
    environment = db.get(Environment, deployment.environment_id)
    if account is None or project is None or environment is None or account.status != "ACTIVE":
        deployment.status = "FAILED"
        deployment.error_code = "ACCOUNT_NOT_ACTIVE"
        deployment.error_message = "The AWS account is missing or no longer verified."
        deployment.locked_by = None
        deployment.completed_at = jobs.now()
        db.commit()
        return deployment.status
    job = Job(db, deployment, environment, project, action, account)
    try:
        ACTIONS[action](job)
    except Exception as exc:  # truthful state, never a silent RUNNING
        logger.exception("deploy job failed", extra={"deployment_id": str(deployment_id)})
        db.rollback()
        deployment = db.get(Deployment, deployment_id)
        if deployment is not None:
            deployment.status = "DESTROY_FAILED" if action == "destroy" else "FAILED"
            deployment.error_code = "RUNNER_ERROR"
            deployment.error_message = _explain(exc)
            deployment.locked_by = None
            deployment.completed_at = jobs.now()
            db.commit()
    if deployment is None:
        return "FAILED"
    db.refresh(deployment)
    return deployment.status


def _explain(exc: Exception) -> str:
    if isinstance(exc, ClientError):
        error = exc.response.get("Error", {})
        return f"AWS refused {exc.operation_name}: {error.get('Code')}. {error.get('Message', '')}"[
            :500
        ]
    return f"{type(exc).__name__}: {str(exc)[:450]}"


def keep_alive(deployment_id: uuid.UUID, owner: str) -> Callable[[], None]:
    """Record liveness every ten seconds until the returned function is called."""
    stop = threading.Event()

    def beat() -> None:
        while not stop.wait(10):
            with SessionLocal() as db:
                jobs.heartbeat(db, deployment_id, owner)

    thread = threading.Thread(target=beat, daemon=True)
    thread.start()

    def finish() -> None:
        stop.set()
        thread.join(timeout=5)

    return finish


def run(*, once: bool, poll_s: float = 3.0, stop: threading.Event | None = None) -> int:
    runner_id = f"{socket.gethostname()}-{os.getpid()}"
    stop = stop or threading.Event()
    while not stop.is_set():
        with SessionLocal() as db:
            jobs.sweep(db)
            claimed = jobs.claim(db, runner_id, jobs.RUNNER_JOBS)
        if claimed is None:
            stop.wait(poll_s)
            continue
        deployment_id, action = claimed
        context = {"deployment_id": str(deployment_id), "action": action}
        logger.info("claimed deployment job", extra=context)
        finish = keep_alive(deployment_id, runner_id)
        try:
            with SessionLocal() as db:
                status = execute(db, deployment_id, action)
        finally:
            finish()
        logger.info("deployment job finished", extra={**context, "status": status})
        if once:
            return 0
    return 0


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--once", action="store_true", help="exit after one job (a fresh container per job)"
    )
    args = parser.parse_args()
    if not aws.deploy_enabled():
        logger.warning("CLOUDPILOT_AWS_* not set: deployments are disabled; idling")
        threading.Event().wait()
    return run(once=args.once)


if __name__ == "__main__":
    sys.exit(main())
