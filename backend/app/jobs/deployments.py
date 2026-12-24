"""The worker's part of a deployment (ADR-040): fetch the source from GitHub and hand it to the
build, and at the end open the application like a visitor. No AWS credentials here: the upload
uses one pre-signed address that accepts one file."""

from __future__ import annotations

import logging
import re
import tempfile
import uuid
from pathlib import Path

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import CloudPilotError
from app.deploy import page, source, verify
from app.deploy.jobs import DeploymentJob
from app.integrations.github_app import GitHubClient
from app.jobs import archive
from app.models import Deployment, DeploymentStep, Environment, Project, Repository
from app.servers.names import PublicOnly

logger = logging.getLogger("cloudpilot.worker")
SERVER_HINT = (
    " Open the port in the firewall of the server and of its provider, and check that the domain "
    "leads to the server."
)


def _put(url: str, path: Path) -> None:
    with path.open("rb") as body:
        httpx.put(
            url,
            content=body,
            headers={"Content-Length": str(path.stat().st_size)},
            timeout=httpx.Timeout(30, write=600, read=120),
        ).raise_for_status()


def _refused(exc: httpx.HTTPError | OSError) -> str:
    """What went wrong, without the message: that one holds the signed address."""
    if not isinstance(exc, httpx.HTTPStatusError):
        return type(exc).__name__
    said = re.search(r"<Code>(\w{1,64})</Code>", exc.response.text[:2000])
    return f"HTTP {exc.response.status_code}" + (f", {said[1]}" if said else "")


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
    repository = job.db.get(Repository, job.deployment.repository_id)
    job.step("SOURCE", "RUNNING")
    # a server fetches the archive itself, after the approval; here only its fingerprint is made
    for_server = job.deployment.server_id is not None
    url = "" if for_server else _take_upload_url(job)
    if repository is None or not (url or for_server):
        job.fail("SOURCE", "SOURCE_UNAVAILABLE", "The source can no longer be fetched; try again.")
        return
    with tempfile.TemporaryDirectory(prefix="source-") as folder:
        try:
            made = archive.build(job.db, github, repository, commit_sha, recipes, Path(folder))
            if url:
                _put(url, made.path)
        except CloudPilotError as exc:
            job.fail("SOURCE", "SOURCE_FETCH_FAILED", exc.message)
            return
        except source.UnsafeArchive as exc:
            job.fail("SOURCE", "SOURCE_REFUSED", str(exc))
            return
        except (httpx.HTTPError, OSError) as exc:
            job.fail("SOURCE", "SOURCE_UPLOAD_FAILED", f"The upload failed ({_refused(exc)}).")
            return
    if job.stopped():
        return
    packed = made.packed
    details = {"sha256": packed.sha256, "size": packed.size, "files": packed.files}
    job.update_config(source=details)
    found = {"submodules": made.submodules, "missing_submodules": made.missing_submodules}
    job.step("SOURCE", "SUCCESS", output={**details, "commit_sha": commit_sha, **found})
    job.hand_over("QUEUED")


def check_health(job: DeploymentJob) -> None:
    job.step("HEALTH_CHECK", "RUNNING")
    outputs = job.deployment.outputs or {}
    # the address of a server is the customer's word: never follow it into our own network
    transport = PublicOnly() if job.deployment.server_id is not None else None
    # the application first, then every service that has an address of its own
    answers = []
    own = sorted((outputs.get("addresses") or {}).items())
    for place in [outputs, *(place for _, place in own)]:
        answers.append(
            verify.http_health(
                str(place.get("health_url")),
                known=place.get("health_known") is not False,
                timeout_s=300,
                transport=transport,
            )
        )
        if not answers[-1].passed:
            break
    health = next((one for one in answers if not one.passed), answers[0])
    job.deployment.health = health.json()
    job.db.commit()
    if health.passed:
        seen = (
            page.look(str(place["url"]), transport=transport)
            for place in [outputs, *(place for _, place in own)]
            if place.get("url")
        )
        note = next(filter(None, seen), None)
        job.step("HEALTH_CHECK", "SUCCESS", output=health.json() | ({"note": note} if note else {}))
        job.finish("SUCCESS")
        job.audit("DEPLOYMENT_SUCCEEDED", url=outputs.get("url"), attempts=health.attempts)
        return
    answer = f"HTTP {health.status_code}" if health.status_code else health.error or "no answer"
    job.fail(
        "HEALTH_CHECK",
        "HEALTH_CHECK_FAILED",
        f"The release runs, but {health.url} answered {answer} after {health.attempts} attempts."
        + (SERVER_HINT if transport else ""),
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
