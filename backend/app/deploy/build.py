"""One image from one source archive, built by CodeBuild in the customer's account (ADR-040)."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from botocore.exceptions import ClientError

from app.deploy.aws import client
from app.deploy.tofu import sanitize

LOG_LINES = 80
KEEP_IMAGES = 30


class BuildFailed(RuntimeError):
    def __init__(self, message: str, log: list[str]) -> None:
        super().__init__(message)
        self.log = log


@dataclass
class BuildProgress:
    build_id: str
    phase: str
    log: list[str] = field(default_factory=list)


def repository_name(project_id: str) -> str:
    return f"cloudpilot/{project_id.replace('-', '')[:12]}"


def source_key(deployment_id: str) -> str:
    return f"builds/{deployment_id}/source.tar.gz"


def ensure_repository(session: Any, name: str, tags: dict[str, str]) -> str:
    """URI of the project's image repository, created on first use. Tags never move to another
    image, and old images are removed so storage does not grow for ever."""
    registry = client(session, "ecr")
    try:
        return str(
            registry.describe_repositories(repositoryNames=[name])["repositories"][0][
                "repositoryUri"
            ]
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "RepositoryNotFoundException":
            raise
    created = registry.create_repository(
        repositoryName=name,
        imageTagMutability="IMMUTABLE",
        imageScanningConfiguration={"scanOnPush": True},
        tags=[{"Key": k, "Value": v} for k, v in tags.items()],
    )["repository"]
    registry.put_lifecycle_policy(
        repositoryName=name,
        lifecyclePolicyText=json.dumps(
            {
                "rules": [
                    {
                        "rulePriority": 1,
                        "description": f"Keep the newest {KEEP_IMAGES} images",
                        "selection": {
                            "tagStatus": "any",
                            "countType": "imageCountMoreThan",
                            "countNumber": KEEP_IMAGES,
                        },
                        "action": {"type": "expire"},
                    }
                ]
            }
        ),
    )
    return str(created["repositoryUri"])


def image_digest(session: Any, repository: str, tag: str) -> str | None:
    """Digest of an image that was already built from the same recipe."""
    try:
        details = client(session, "ecr").describe_images(
            repositoryName=repository, imageIds=[{"imageTag": tag}]
        )["imageDetails"]
    except ClientError as exc:
        if exc.response["Error"]["Code"] in {
            "ImageNotFoundException",
            "RepositoryNotFoundException",
        }:
            return None
        raise
    return str(details[0]["imageDigest"]) if details else None


def run_build(
    session: Any,
    *,
    project: str,
    bucket: str,
    archive_sha256: str,
    deployment_id: str,
    image: str,
    recipe: dict[str, Any],
    report: Callable[[BuildProgress], None],
    timeout_s: int = 2400,
    poll_s: float = 5,
) -> int:
    """Start the build and follow it. Returns how many seconds it took."""
    arguments = recipe.get("build_args") or {}
    values = {
        "SOURCE_BUCKET": bucket,
        "SOURCE_KEY": source_key(deployment_id),
        "SOURCE_SHA256": archive_sha256,
        "IMAGE": image,
        "CONTEXT": recipe["context"],
        "DOCKERFILE": recipe["dockerfile"],
        "BUILD_ARGS": " ".join(sorted(arguments)),
        **arguments,
    }
    builder = client(session, "codebuild")
    build_id = str(
        builder.start_build(
            projectName=project,
            idempotencyToken=deployment_id,
            environmentVariablesOverride=[
                {"name": k, "value": v, "type": "PLAINTEXT"} for k, v in values.items()
            ],
        )["build"]["id"]
    )
    started = time.monotonic()
    while True:
        build = builder.batch_get_builds(ids=[build_id])["builds"][0]
        progress = BuildProgress(
            build_id, str(build.get("currentPhase", "QUEUED")), _log_tail(session, build)
        )
        report(progress)
        status = build["buildStatus"]
        if status == "SUCCEEDED":
            return round(time.monotonic() - started)
        if status != "IN_PROGRESS":
            raise BuildFailed(_reason(build, status), progress.log)
        if time.monotonic() - started > timeout_s:
            builder.stop_build(id=build_id)
            raise BuildFailed(
                f"The build took longer than {timeout_s // 60} minutes.", progress.log
            )
        time.sleep(poll_s)


def _reason(build: dict[str, Any], status: str) -> str:
    failed: dict[str, Any] = next(
        (p for p in build.get("phases", []) if p.get("phaseStatus") == "FAILED"), {}
    )
    phase = failed.get("phaseType", "")
    if status == "TIMED_OUT":
        return "The build reached its time limit."
    if phase == "PRE_BUILD":
        return "The build could not fetch the source or sign in to the image registry."
    if phase == "POST_BUILD":
        return "The image was built but could not be stored in the registry."
    return "The image did not build; the log shows the command that failed."


def _log_tail(session: Any, build: dict[str, Any]) -> list[str]:
    logs = build.get("logs") or {}
    if not logs.get("groupName") or not logs.get("streamName"):
        return []
    try:
        events = client(session, "logs").get_log_events(
            logGroupName=logs["groupName"],
            logStreamName=logs["streamName"],
            limit=LOG_LINES,
            startFromHead=False,
        )["events"]
    except ClientError:  # the stream appears a moment after the build starts
        return []
    return [sanitize(e["message"].rstrip())[:500] for e in events]


def delete_source(session: Any, bucket: str, deployment_id: str) -> None:
    client(session, "s3").delete_object(Bucket=bucket, Key=source_key(deployment_id))
