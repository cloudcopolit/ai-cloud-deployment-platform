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
import signal
import socket
import sys
import threading
import uuid
from collections.abc import Callable, Collection
from dataclasses import dataclass
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError
from cloudpilot_ai.architecture.pricing import load_prices
from cloudpilot_ai.words import counted
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.alerts.rest import came_to_rest
from app.core import beats, metrics
from app.core.config import settings
from app.db.session import SessionLocal
from app.deploy import (
    aws,
    build,
    costs,
    delivery,
    jobs,
    policy,
    power,
    quotas,
    release,
    review,
    sealing,
    secrets_store,
    sharing,
    verify,
)
from app.deploy.onboarding import OnboardingNames, build_project
from app.deploy.progress import Progress
from app.deploy.protection import protected
from app.deploy.tofu import TofuError, Workspace, file_sha256
from app.models import (
    AWSAccount,
    Deployment,
    Environment,
    EnvironmentVariable,
    InfrastructureResource,
    Project,
)
from app.modules.billing import budget
from app.modules.environments.lookup import live_deployment
from app.servers import runner as on_server
from app.servers import signing

logger = logging.getLogger("cloudpilot.deploy")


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

    def credentials(self) -> aws.JobAccess:
        name = f"cp-{self.deployment.id.hex[:8]}-{self.action}-{self.deployment.attempts}"
        # read here: a renewal happens in another thread, where the row may not be touched
        role_arn, external_id = self.account.role_arn or "", self.account.external_id
        access = aws.JobAccess(
            lambda: aws.assume(role_arn, external_id=external_id, session_name=name)
        )
        self.deployment.sessions = [
            *(self.deployment.sessions or []),
            {"action": self.action, "session_name": name, "at": jobs.now().isoformat()},
        ]
        self.db.commit()
        return access

    def workspace(self, creds: aws.JobAccess) -> Workspace:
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


def _shown(job: Job, step: str, total: int | None = None) -> Progress:
    return Progress(lambda state: job.step(step, "RUNNING", output=state), total=total)


def _pieces(plan: dict[str, Any] | None) -> int | None:
    """Pieces of work in a plan. Replacing is one change and two of them."""
    said = plan or {}
    return sum(
        int(said.get(kind) or 0) * times
        for kind, times in (("add", 1), ("change", 1), ("destroy", 1), ("replace", 2))
    )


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
                together=any("lay" in r for r in recipes),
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
        message = "The changes could not be worked out. The lines under this step say why."
        job.fail("PLAN", "PLAN_FAILED", message, _tail(exc))
        return
    finally:
        ws.cleanup()

    if job.stopped():
        return
    summary = policy.summarize(plan_json)
    cost = policy.plan_cost(plan_json, load_prices(job.region))
    most = min(float(job.config["monthly_budget_usd"]), settings.deploy_monthly_cost_cap_usd)
    checks = policy.check_plan(
        plan_json,
        region=job.region,
        environment_id=str(job.environment.id),
        private=bool(job.variables.get("allowed_cidrs")),
        cost=cost,
        monthly_budget=most,
    )
    if room := quotas.network_room(session, plan_json, job.region):
        checks.append(room)
    if room := quotas.compute_room(session, job.variables, job.region):
        checks.append(room)
    if guests := sharing.guests_of(job.db, job.environment.id):
        names = [f"{project.name} / {guest.name}" for guest, project in guests]
        checks.append(policy.network_stays(plan_json, names))
    monthly = float(cost["monthly_total"])
    if said := budget.allows(job.db, job.project.team_id, job.environment.id, monthly):
        checks.append(policy.Check("team_budget", *said))
    d.plan_hash = plan_hash
    d.plan_summary = {
        **summary.counts(),
        "resources": summary.resources,
        "tofu_version": plan_json.get("terraform_version"),
        "plan_key": ws.plan_key(plan_hash),
    }
    d.cost_estimate = cost
    job.db.commit()
    job.step(
        "PLAN",
        "SUCCESS",
        output={
            **summary.counts(),
            "log_tail": result.tail[-25:] or init.tail[-10:],
        },
    )
    review.conclude(job, summary, checks)


# ───────────────────────── apply ─────────────────────────
def run_apply(job: Job) -> None:
    if review.use_approval(job) is None:
        return
    job.step("APPLY", "RUNNING")
    job.audit("APPLY_STARTED")
    creds = job.credentials()
    session = aws.session_for(creds, job.region)
    if not power.wake_for(job.db, job.environment.id, session):
        job.fail(
            "APPLY",
            "ENVIRONMENT_ASLEEP",
            "The environment was outside of its working hours, and its database did not start "
            "again in time. Nothing was changed.",
        )
        return
    if not _apply_infrastructure(job, creds, session):
        return
    done = _run_release_command(job, session)
    if done is not None and _roll_out(job, session, done):
        # the worker looks at the application from the outside, without AWS credentials
        job.hand_over("VERIFY_QUEUED")


def _apply_infrastructure(job: Job, creds: aws.JobAccess, session: Any) -> bool:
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
        progress = _shown(job, "APPLY", total=_pieces(d.plan_summary))
        try:
            result = ws.apply(local, progress)
        except TofuError as exc:
            found = _record_resources(job, ws, "FAILED")
            job.fail(
                "APPLY",
                "APPLY_FAILED",
                f"AWS refused one of the changes, so the release stopped halfway. The environment "
                f"now has {counted(len(found), 'resource')}. Deploy again to go on from there, or "
                "destroy the environment.",
                {**progress.state(), **_tail(exc), "resources_created": len(found)},
            )
            return False
        d.outputs = ws.outputs()
        found = _record_resources(job, ws, "ACTIVE")
    finally:
        ws.cleanup()
    job.step("APPLY", "SUCCESS", output={"log_tail": result.tail[-20:], "resources": len(found)})
    job.audit("APPLY_SUCCEEDED", resources=len(found))
    return True


def _run_release_command(job: Job, session: Any) -> set[str] | None:
    """The jobs of the release that are done now, because a command needed them; None when one of
    them failed."""
    secret = job.variables.get("app_secret")
    # a copy for a pull request reads the secret of another environment, whose releases decide
    # which versions stay
    if secret and job.environment.preview_of_id is None:
        secrets_store.keep_version(session, secret["arn"], secret["version_id"])
    commands = job.config.get("release_commands") or []
    if not commands:
        job.step("RELEASE", "SKIPPED")
        return set()
    first = commands[0]
    outputs = job.deployment.outputs or {}
    ready, done = release.get_ready(
        session,
        outputs,
        [item["service"] for item in commands],
        after=job.config.get("start_order") or {},
        skip=_done_before(job),
        report=lambda state: job.step("RELEASE", "RUNNING", output={**first, **state}),
    )
    nobody_notices = (
        "The previous release keeps running."
        if live_deployment(job.db, job.environment.id)
        else "No release is running yet."
    )
    if ready and not ready.ok:
        job.fail(
            "RELEASE",
            "RELEASE_COMMAND_FAILED",
            f"'{first['command']}' did not run, because something it needs did not work. "
            f"{ready.reason.rstrip('.')}. {nobody_notices}",
            {
                "command": first["command"],
                "log_tail": ready.log,
                "failed": ready.failed,
                "ready": list(ready.ready),
            },
        )
        return None
    there = {"ready": list(ready.ready)} if ready else {}
    log: list[str] = []
    for item in commands:
        service, command = item["service"], item["command"]
        job.step("RELEASE", "RUNNING", output={**there, "command": command, "service": service})
        result = release.run_command(session, outputs, service, command)
        log = [*log, *result.log][-60:]
        if not result.ok:
            said = release.own_words(result.log)
            job.fail(
                "RELEASE",
                "RELEASE_COMMAND_FAILED",
                f"'{command}' did not succeed. "
                + (f"It said: {said.rstrip('.')}. " if said else f"{result.reason} ")
                + nobody_notices,
                {
                    **there,
                    "command": command,
                    "exit_code": result.exit_code,
                    "log_tail": result.log,
                },
            )
            return None
    all_of_them = "; ".join(item["command"] for item in commands)
    output = {**there, "command": all_of_them, "exit_code": 0, "log_tail": log}
    job.step("RELEASE", "SUCCESS", output=output)
    return done


def _roll_out(job: Job, session: Any, done: Collection[str]) -> bool:
    outputs = job.deployment.outputs or {}
    follows = _replaces_what_people_see(job.deployment.plan_summary)
    if not outputs.get("services"):  # files only: the new address of the bucket is the release
        if not follows:
            job.step("ROLLOUT", "SKIPPED")
            return True
        job.step("ROLLOUT", "RUNNING")
        return _reach_every_place(job, session, {"note": "every visitor gets the new files"})
    job.step("ROLLOUT", "RUNNING")
    result = release.roll_out(
        session,
        outputs,
        after=job.config.get("start_order") or {},
        skip=[*_done_before(job), *done],
        report=lambda state: job.step("ROLLOUT", "RUNNING", output=state),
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
            output | {"failed": result.failed, "ready": list(result.ready)},
        )
        return False
    if follows:
        return _reach_every_place(job, session, output)
    job.step("ROLLOUT", "SUCCESS", output=output)
    return True


def _done_before(job: Job) -> list[str]:
    """Jobs that only have to run when they change: the databases are there already."""
    once = job.config.get("jobs_once") or []
    live = live_deployment(job.db, job.environment.id) if once else None
    earlier = ((live.config or {}).get("variables") or {}).get("services", {}) if live else {}
    return [
        name
        for name in once
        if earlier.get(name) and earlier[name] == job.variables["services"][name]
    ]


def _replaces_what_people_see(plan: dict[str, Any] | None) -> bool:
    """An address that is in use changed. A new one needs no waiting: the health check sees when it
    answers, long before CloudFront has told its last place."""
    return any(
        r["type"] == "aws_cloudfront_distribution" and r["action"] not in ("create", "delete")
        for r in (plan or {}).get("resources", [])
    )


def _reach_every_place(job: Job, session: Any, output: dict[str, Any]) -> bool:
    if release.reach_every_place(session, str((job.deployment.outputs or {})["distribution_id"])):
        job.step("ROLLOUT", "SUCCESS", output=output)
        return True
    job.fail(
        "ROLLOUT",
        "EDGE_TIMEOUT",
        "The new release is ready, but CloudFront has not brought it to all its places after 20 "
        "minutes. It goes on by itself; some visitors still see the release before.",
        output,
    )
    return False


# ───────────────────────── destroy ─────────────────────────
def run_destroy(job: Job) -> None:
    d = job.deployment
    job.step("DESTROY", "RUNNING")
    job.audit("DESTROY_STARTED")
    creds = job.credentials()
    ws = job.workspace(creds)
    session = aws.session_for(creds, job.region)
    if job.environment.power != "ON":
        power.wake_for(job.db, job.environment.id, session)  # AWS deletes no stopped database
    try:
        ws.init()
        if edge := (d.outputs or {}).get("distribution_id"):
            try:
                release.close_the_door(session, edge)
            except (ClientError, BotoCoreError):  # OpenTofu does it too, only later
                logger.warning("the distribution was not turned off early", exc_info=True)
        try:
            result = ws.destroy(_shown(job, "DESTROY"))
        except TofuError as exc:
            left = _record_resources(job, ws, "ACTIVE")
            message = (
                f"AWS refused to delete something. Still there: {counted(len(left), 'resource')}. "
                "Destroy the environment again."
            )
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
    _forget_builds(job, session)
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
        sharing.leave(job.db, job.environment.id)
        job.step("VERIFY_CLEAN", "SUCCESS", output=d.destroy_check)
        job.finish("DESTROYED")
        job.audit("DESTROYED", kept=check.kept, indexed_but_gone=len(check.indexed_but_gone))
        return
    message = (
        f"Still there: {counted(len(check.remaining), 'resource')} of this environment. "
        "Destroy it again."
    )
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


def _forget_builds(job: Job, session: Any) -> None:
    """The project's images and published files, unless another of its environments may still use
    them. Otherwise they would cost a few cents every month, for ever and for nothing."""
    elsewhere = job.db.scalar(
        select(Environment.id).where(
            Environment.project_id == job.project.id,
            Environment.id != job.environment.id,
            Environment.aws_account_id == job.account.id,
            Environment.archived_at.is_(None),
        )
    )
    if elsewhere is not None:
        return
    if job.variables.get("services"):
        build.delete_repository(session, build.repository_name(str(job.project.id)))
    if job.variables.get("site"):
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
    if deployment.server_id is not None:
        return on_server.execute(db, deployment, action)
    account = db.get(AWSAccount, deployment.aws_account_id)
    project = db.get(Project, deployment.project_id)
    environment = db.get(Environment, deployment.environment_id)
    if account is None or project is None or environment is None or account.status != "ACTIVE":
        deployment.status = "FAILED"
        deployment.error_code = "ACCOUNT_NOT_ACTIVE"
        deployment.error_message = "The AWS account is missing or no longer verified."
        deployment.locked_by = None
        deployment.completed_at = jobs.now()
        came_to_rest(db, deployment)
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
            jobs.end_running_steps(db, deployment)
            came_to_rest(db, deployment)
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


def _keep_hours(db: Session) -> bool:
    """One short step for an environment that should run and does not, or the other way round."""
    try:
        return power.step(db)
    except Exception:
        logger.exception("working hours could not be kept")
        db.rollback()
        return False


def _read_costs(db: Session) -> bool:
    """What our resources cost in one account, once a day where the team wants that."""
    try:
        return costs.step(db)
    except Exception:
        logger.exception("costs could not be read")
        db.rollback()
        return False


def _seal_logs(db: Session) -> bool:
    try:
        return sealing.step(db)
    except Exception:
        logger.exception("the logs could not be sealed")
        db.rollback()
        return False


def _start_delivery(db: Session) -> bool:
    try:
        return delivery.replan_next(db) or delivery.start_next(db)
    except Exception:  # a mistake in one must not stop the others; it comes back later
        logger.exception("a delivery could not be started")
        return True


def run(*, once: bool, poll_s: float = 3.0, stop: threading.Event | None = None) -> int:
    runner_id = f"{socket.gethostname()}-{os.getpid()}"
    stop = stop or threading.Event()
    while not stop.is_set():
        with SessionLocal() as db:
            jobs.sweep(db)
            on_server.sweep(db)
            short_only = settings.deploy_short_jobs_only
            claimed = jobs.claim(db, runner_id, jobs.RUNNER_JOBS, short_only=short_only)
            # new code becomes a deployment; its build is the next job
            steps = (_keep_hours, _start_delivery, _read_costs, _seal_logs)
            if claimed is None and any(step(db) for step in steps):
                continue
        if claimed is None:
            stop.wait(poll_s)
            continue
        deployment_id, action = claimed
        context = {"deployment_id": str(deployment_id), "action": action}
        logger.info("claimed deployment job", extra=context)
        finish = keep_alive(deployment_id, runner_id)
        try:
            with protected(settings.deploy_job_timeout_s // 60), SessionLocal() as db:
                status = execute(db, deployment_id, action)
        finally:
            finish()
        logger.info("deployment job finished", extra={**context, "status": status})
        metrics.emit({"Jobs": (1, "Count")}, Action=action, Status=status)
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
    # asked to stop: finish the job, take no other
    stop = threading.Event()
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: stop.set())
    metrics.say_alive("runner", stop)
    beats.start("runner", stop)
    if not (aws.deploy_enabled() or signing.can_sign()):
        logger.warning("neither CLOUDPILOT_AWS_* nor AGENT_SIGNING_KEY is set; idling")
        stop.wait()
        return 0
    with SessionLocal() as db:
        signing.announce(db)
    return run(once=args.once, stop=stop)


if __name__ == "__main__":
    sys.exit(main())
