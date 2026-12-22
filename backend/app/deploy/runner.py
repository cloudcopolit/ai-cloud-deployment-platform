"""The deploy runner (ADR-026/029/032): claims one deployment job, acts in the customer's AWS
account, and exits. Compose restarts the container, so every job gets a fresh one.

    python -m app.deploy.runner --once

QUEUED         -> build what does not exist yet, then plan and check
APPLY_QUEUED   -> apply the approved plan, run the release commands, roll out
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
from app.deploy import (
    aws,
    build,
    delivery,
    jobs,
    policy,
    quotas,
    release,
    secrets_store,
    standing,
    verify,
)
from app.deploy.onboarding import OnboardingNames, build_project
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
from app.modules.environments.service import live_deployment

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

    @property
    def sites_bucket(self) -> str:
        return OnboardingNames(self.account.aws_account_id, self.account.id.hex[:8]).sites_bucket

    @property
    def is_built(self) -> bool:
        """Every container has an image and a planned site has its files."""
        images = [s["image"] for s in self.variables.get("services", {}).values()]
        return all(images) and bool(self.variables.get("site") or not self.config.get("has_site"))

    def use_results(self, results: dict[str, Any]) -> None:
        """Put images and the site's folder where the stack expects them."""
        owners, variables = self.config["image_owners"], self.variables
        services = {
            name: {**service, "image": service["image"] or results[owners[name]]}
            for name, service in variables["services"].items()
        }
        site = next((r for r in results.values() if isinstance(r, dict)), variables.get("site"))
        self.deployment.image_uri = next((s["image"] for s in services.values()), None)
        self.update_config(variables={**variables, "services": services, "site": site})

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
def _known_results(job: Job, session: Any, recipes: list[dict[str, Any]]) -> dict[str, Any]:
    """Results of recipes that were built before, by service: an image, or a published site."""
    repository = build.repository_name(str(job.project.id))
    registry = f"{job.account.aws_account_id}.dkr.ecr.{job.region}.amazonaws.com/{repository}"
    found: dict[str, Any] = {}
    for recipe in recipes:
        if recipe["output"] == "site":
            result: Any = build.site_release(
                session, job.sites_bucket, build.site_prefix(str(job.project.id)), recipe["tag"]
            )
        else:
            digest = build.image_digest(session, repository, recipe["tag"])
            result = f"{registry}@{digest}" if digest else None
        if result:
            found[recipe["service"]] = result
    return found


def _build(job: Job, session: Any) -> bool:
    """Turn the uploaded source into images in the customer's registry and files in the bucket of
    their sites. False = the job is finished."""
    d, recipes = job.deployment, job.config["recipes"]
    source = job.config.get("source") or {}
    job.status("BUILDING")
    job.step("BUILD", "RUNNING")
    tags = {"cloudpilot:project-id": str(job.project.id), "cloudpilot:managed-by": "cloudpilot"}
    name = build.repository_name(str(job.project.id))
    uri = f"{job.account.aws_account_id}.dkr.ecr.{job.region}.amazonaws.com/{name}"
    if any(r["output"] == "image" for r in recipes):
        uri = build.ensure_repository(session, name, tags)
    known = _known_results(job, session, recipes)
    todo = [r for r in recipes if r["service"] not in known]
    seconds = 0

    def show(progress: dict[str, build.BuildProgress]) -> None:
        if job.is_unwanted():
            raise build.Unwanted
        newest = next((p for p in progress.values() if p.phase != "COMPLETED"), None)
        job.step(
            "BUILD",
            "RUNNING",
            output={
                "phase": newest.phase if newest else "COMPLETED",
                "services": {name: p.phase for name, p in progress.items()},
                "log_tail": newest.log if newest else [],
            },
        )

    try:
        if todo:
            seconds = build.run_builds(
                session,
                [build.Build(r["service"], r, f"{uri}:{r['tag']}") for r in todo],
                project=build_project(job.account.id.hex[:8]),
                bucket=job.bucket,
                archive_sha256=source["sha256"],
                deployment_id=str(d.id),
                sites_bucket=job.sites_bucket,
                prefix=build.site_prefix(str(job.project.id)),
                report=show,
            )
            known |= _known_results(job, session, todo)
    except build.BuildFailed as exc:
        job.fail("BUILD", "BUILD_FAILED", str(exc), {"log_tail": exc.log})
        return False
    except build.Unwanted:
        job.stopped()
        return False
    finally:
        build.delete_source(session, job.bucket, str(d.id))
    if missing := [r["service"] for r in recipes if r["service"] not in known]:
        job.fail(
            "BUILD", "RESULT_MISSING", f"The build of {', '.join(missing)} left nothing behind."
        )
        return False
    job.use_results(known)
    built = [r["service"] for r in todo]
    output = {"built": built, "reused": sorted(known.keys() - set(built)), "seconds": seconds}
    job.step("BUILD", "SUCCESS", output=output)
    job.audit("BUILT", **output)
    job.status("PLANNING")
    return True


# ───────────────────────── plan ─────────────────────────
def run_plan(job: Job) -> None:
    d = job.deployment
    creds = job.credentials()
    session = aws.session_for(creds, job.region)
    if not job.is_built and not _build(job, session):
        return
    if job.stopped():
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

    if job.stopped():
        return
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
    if room := quotas.network_room(session, plan_json, job.region):
        checks.append(room)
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
        return
    job.audit("PLAN_CREATED", add=summary.add, monthly_cost=cost["monthly_total"])
    live = live_deployment(job.db, job.environment.id)
    allowed = standing.verdict(job.db, d, job.environment, job.project, live, summary)
    if allowed.approved_by is not None:
        standing.grant(job, allowed)
        return
    if allowed.reason:
        job.step("APPROVAL", "QUEUED", output={"needs_a_person": allowed.reason})
    job.finish("AWAITING_APPROVAL")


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
    commands = job.config.get("release_commands") or []
    if not commands:
        job.step("RELEASE", "SKIPPED")
        return True
    log: list[str] = []
    for item in commands:
        service, command = item["service"], item["command"]
        job.step("RELEASE", "RUNNING", output={"command": command, "service": service})
        result = release.run_command(session, job.deployment.outputs or {}, service, command)
        log = [*log, *result.log][-60:]
        if not result.ok:
            job.fail(
                "RELEASE",
                "RELEASE_COMMAND_FAILED",
                f"'{command}' did not succeed. {result.reason} The previous release keeps running.",
                {"command": command, "exit_code": result.exit_code, "log_tail": result.log},
            )
            return False
    done = "; ".join(item["command"] for item in commands)
    job.step("RELEASE", "SUCCESS", output={"command": done, "exit_code": 0, "log_tail": log})
    return True


def _roll_out(job: Job, session: Any) -> bool:
    outputs = job.deployment.outputs or {}
    if not outputs.get("services"):  # files only: the new address of the bucket is the release
        job.step("ROLLOUT", "SKIPPED")
        return True
    job.step("ROLLOUT", "RUNNING")
    result = release.roll_out(session, outputs)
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
    _forget_site(job, session)
    job.step(
        "DESTROY",
        "SUCCESS",
        output={"log_tail": result.tail[-15:], "remaining_in_state": len(left)},
    )
    job.step("VERIFY_CLEAN", "RUNNING")
    check = verify.verify_destroyed(
        session, str(job.environment.id), name_prefix=f"cp-{job.environment.id.hex[:8]}"
    )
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


def _forget_site(job: Job, session: Any) -> None:
    """The project's published files, unless another of its environments may still show them."""
    elsewhere = job.db.scalar(
        select(Environment.id).where(
            Environment.project_id == job.project.id,
            Environment.id != job.environment.id,
            Environment.aws_account_id == job.account.id,
            Environment.archived_at.is_(None),
        )
    )
    if elsewhere is None and job.variables.get("site"):
        build.delete_sites(session, job.sites_bucket, build.site_prefix(str(job.project.id)))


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


def _start_delivery(db: Session) -> bool:
    try:
        return delivery.start_next(db)
    except Exception:  # a mistake in one must not stop the others; it comes back later
        logger.exception("a delivery could not be started")
        return True


def run(*, once: bool, poll_s: float = 3.0, stop: threading.Event | None = None) -> int:
    runner_id = f"{socket.gethostname()}-{os.getpid()}"
    stop = stop or threading.Event()
    while not stop.is_set():
        with SessionLocal() as db:
            jobs.sweep(db)
            claimed = jobs.claim(db, runner_id, jobs.RUNNER_JOBS)
            # new code becomes a deployment; its build is the next job
            if claimed is None and _start_delivery(db):
                continue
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
