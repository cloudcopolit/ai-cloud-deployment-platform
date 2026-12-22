"""The worker's part of a deployment (ADR-040): fetch the source from GitHub and hand it to the
build, and at the end open the application like a visitor. No AWS credentials here: the upload
uses one pre-signed address that accepts one file."""

from __future__ import annotations

import logging
import tempfile
import uuid
from pathlib import Path

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import CloudPilotError
from app.deploy import source, verify
from app.deploy.jobs import DeploymentJob
from app.integrations.github_app import GitHubClient
from app.jobs import submodules
from app.models import Deployment, DeploymentStep, Environment, Project, Repository

logger = logging.getLogger("cloudpilot.worker")


def _put(url: str, path: Path) -> None:
    with path.open("rb") as body:
        httpx.put(
            url,
            content=body,
            headers={"Content-Length": str(path.stat().st_size)},
            timeout=httpx.Timeout(30, write=600, read=120),
        ).raise_for_status()


def _take_upload_url(job: DeploymentJob) -> str:
    """The address is a short-lived credential: it leaves the database when it is used."""
    step = job.db.scalar(
        select(DeploymentStep).where(
            DeploymentStep.deployment_id == job.deployment.id, DeploymentStep.step_type == "SOURCE"
        )
    )
    url = str(((step.input_data if step else None) or {}).get("upload_url", ""))
    if step is not None:
        step.input_data = None
        job.db.commit()
    return url


def fetch_source(job: DeploymentJob, github: GitHubClient) -> None:
    recipes = job.config["recipes"]
    commit_sha = recipes[0]["commit_sha"]
    files = {path: text for recipe in recipes for path, text in recipe["files"].items()}
    repository = job.db.get(Repository, job.deployment.repository_id)
    job.step("SOURCE", "RUNNING")
    url = _take_upload_url(job)
    if repository is None or not url:
        job.fail("SOURCE", "SOURCE_UNAVAILABLE", "The source can no longer be fetched; try again.")
        return
    with tempfile.TemporaryDirectory(prefix="source-") as folder:
        archive, packed_path = Path(folder, "github.tar.gz"), Path(folder, "source.tar.gz")
        address, most = (repository.owner, repository.name), settings.source_archive_max_mb * 10**6
        try:
            size = github.download_archive(*address, commit_sha, archive, most)
            extra = submodules.fetch(github, *address, commit_sha, Path(folder), most - size)
            packed = source.pack(archive, packed_path, files, extra.archives)
            _put(url, packed_path)
        except CloudPilotError as exc:
            job.fail("SOURCE", "SOURCE_FETCH_FAILED", exc.message)
            return
        except source.UnsafeArchive as exc:
            job.fail("SOURCE", "SOURCE_REFUSED", str(exc))
            return
        except (httpx.HTTPError, OSError) as exc:
            # the message of an HTTP error holds the signed address: never keep it
            job.fail("SOURCE", "SOURCE_UPLOAD_FAILED", f"The upload failed ({type(exc).__name__}).")
            return
    if job.stopped():
        return
    details = {"sha256": packed.sha256, "size": packed.size, "files": packed.files}
    job.update_config(source=details)
    found = {"submodules": sorted(extra.archives), "missing_submodules": extra.missing}
    job.step("SOURCE", "SUCCESS", output={**details, "commit_sha": commit_sha, **found})
    job.hand_over("QUEUED")


def check_health(job: DeploymentJob) -> None:
    job.step("HEALTH_CHECK", "RUNNING")
    outputs = job.deployment.outputs or {}
    health = verify.http_health(str(outputs.get("health_url")), timeout_s=300)
    job.deployment.health = health.json()
    job.db.commit()
    if health.passed:
        job.step("HEALTH_CHECK", "SUCCESS", output=health.json())
        job.finish("SUCCESS")
        job.audit("DEPLOYMENT_SUCCEEDED", url=outputs.get("url"), attempts=health.attempts)
        return
    answer = f"HTTP {health.status_code}" if health.status_code else health.error or "no answer"
    job.fail(
        "HEALTH_CHECK",
        "HEALTH_CHECK_FAILED",
        f"The release runs, but {health.url} answered {answer} after {health.attempts} attempts.",
        health.json(),
    )


def execute(db: Session, deployment_id: uuid.UUID, action: str, github: GitHubClient) -> None:
    deployment = db.get(Deployment, deployment_id)
    environment = db.get(Environment, deployment.environment_id) if deployment else None
    project = db.get(Project, deployment.project_id) if deployment else None
    if deployment is None or environment is None or project is None:
        return
    job = DeploymentJob(db, deployment, environment, project, action)
    try:
        if action == "source":
            fetch_source(job, github)
        else:
            check_health(job)
    except Exception as exc:  # truthful state, never a silent RUNNING
        logger.exception("deployment_step_failed", extra={"context": {"id": str(deployment_id)}})
        db.rollback()
        step = "SOURCE" if action == "source" else "HEALTH_CHECK"
        job.fail(step, "WORKER_ERROR", f"Internal error ({type(exc).__name__}).")
