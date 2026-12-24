"""Images and static sites from one source archive, built by CodeBuild in the customer's account
(ADR-040)."""

from __future__ import annotations

import contextlib
import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from botocore.exceptions import ClientError
from cloudpilot_ai.deployment.dockerfile.providers.static import WEB_ROOT

from app.deploy.aws import client
from app.deploy.tofu import sanitize

LOG_LINES = 80
MOST_AT_ONCE = 5  # a new account may run only a few builds at the same moment
KEEP_IMAGES = 60  # of every service of the project together


class Unwanted(RuntimeError):
    """Somebody cancelled the deployment while it was being built."""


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


def delete_repository(session: Any, name: str) -> None:
    try:
        client(session, "ecr").delete_repository(repositoryName=name, force=True)
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "RepositoryNotFoundException":
            raise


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


def site_prefix(project_id: str) -> str:
    return project_id.replace("-", "")[:12]


def site_release(session: Any, bucket: str, prefix: str, tag: str) -> dict[str, Any] | None:
    """What an earlier build of the same recipe published, or None."""
    try:
        body = client(session, "s3").get_object(
            Bucket=bucket, Key=f"manifests/{prefix}/{tag}.json"
        )["Body"]
    except ClientError as exc:
        # without the right to list, AWS says a missing object is forbidden
        if exc.response["Error"]["Code"] in {"NoSuchKey", "404", "AccessDenied"}:
            return None
        raise
    manifest = json.loads(body.read())
    return {
        "bucket": bucket,
        "release": f"{prefix}/{manifest['folder']}",
        "spa": bool(manifest["spa"]),
    }


def delete_sites(session: Any, bucket: str, prefix: str) -> None:
    """Every release a project published, and what the builds noted about them."""
    storage = client(session, "s3")
    for start in (f"{prefix}/", f"manifests/{prefix}/"):
        while True:
            page = storage.list_objects_v2(Bucket=bucket, Prefix=start, MaxKeys=1000)
            keys = [{"Key": item["Key"]} for item in page.get("Contents", [])]
            if not keys:
                break
            storage.delete_objects(Bucket=bucket, Delete={"Objects": keys, "Quiet": True})


@dataclass(frozen=True)
class Build:
    """One recipe to run. ``image`` is the registry address with the recipe's tag."""

    service: str
    recipe: dict[str, Any]
    image: str


def grouped(builds: list[Build]) -> list[list[Build]]:
    """Images of one Dockerfile on one machine, where what they share is made once, and copies of
    other people's images together; the rest spread over the machines that may run."""
    shared: dict[tuple[str, str], list[Build]] = {}
    for item in builds:
        recipe = item.recipe
        kind = ("copies", "") if recipe["files"] else (recipe["dockerfile"], recipe["context"])
        shared.setdefault(kind, []).append(item)
    groups = sorted(shared.values(), key=len, reverse=True)
    full, rest = groups[:MOST_AT_ONCE], groups[MOST_AT_ONCE:]
    for group in rest:
        min(full, key=len).extend(group)
    return full


def _of_a_group(group: list[Build], source: dict[str, str]) -> dict[str, str]:
    repository = group[0].image.rpartition(":")[0]
    return {
        **source,
        "OUTPUT": "image",
        "IMAGE": repository,
        "REPOSITORY": repository,
        "BUILD_SERVICES": " ".join(item.service for item in group),
    }


def _states(
    group: list[Build], build_id: str, phase: str, log: list[str]
) -> dict[str, BuildProgress]:
    """How far each image of a group is, from the lines our script prints."""
    found = {}
    for item in group:
        said = [x for x in log if x.startswith(f"==> {item.service}: ")]
        last = said[-1].partition(": ")[2] if said else ""
        state = (
            "COMPLETED"
            if last.startswith("ready")
            else "FAILED"
            if last.startswith("failed")
            else "BUILD"
            if last
            else "QUEUED"
            if phase == "BUILD"
            else phase
        )
        found[item.service] = BuildProgress(build_id, state, log)
    return found


def _values(build: Build, source: dict[str, str], site: dict[str, str]) -> dict[str, str]:
    arguments = build.recipe.get("build_args") or {}
    output = build.recipe["output"]
    return {
        **source,
        "OUTPUT": output,
        "IMAGE": build.image,
        "CONTEXT": build.recipe["context"],
        "DOCKERFILE": build.recipe["dockerfile"],
        "BUILD_ARGS": " ".join(sorted(arguments)),
        **(site if output == "site" else {}),
        **arguments,
    }


def run_builds(
    session: Any,
    builds: list[Build],
    *,
    project: str,
    bucket: str,
    archive_sha256: str,
    deployment_id: str,
    sites_bucket: str,
    prefix: str,
    report: Callable[[dict[str, BuildProgress]], None],
    together: bool = False,
    timeout_s: int = 2400,
    poll_s: float = 5,
) -> int:
    """Start every build at once and follow them. The first failure stops the others, and so does
    an exception from ``report``. ``together``: several images on one machine. Returns how many
    seconds the slowest took."""
    source = {
        "SOURCE_BUCKET": bucket,
        "SOURCE_KEY": source_key(deployment_id),
        "SOURCE_SHA256": archive_sha256,
    }
    site = {"SITE_BUCKET": sites_bucket, "SITE_PREFIX": prefix, "SITE_FILES": WEB_ROOT}
    builder = client(session, "codebuild")
    waiting: dict[str, list[Build]] = {}  # build id -> what it makes
    for number, group in enumerate(grouped(builds) if together else [[b] for b in builds]):
        values = _of_a_group(group, source) if together else _values(group[0], source, site)
        started_build = builder.start_build(
            projectName=project,
            idempotencyToken=f"{deployment_id}-{number}",
            environmentVariablesOverride=[
                {"name": k, "value": v, "type": "PLAINTEXT"} for k, v in values.items()
            ],
        )["build"]
        waiting[str(started_build["id"])] = group
    started = time.monotonic()
    progress: dict[str, BuildProgress] = {}
    try:
        while True:
            for state in builder.batch_get_builds(ids=list(waiting))["builds"]:
                build_id, status = str(state["id"]), state["buildStatus"]
                group, phase = waiting[build_id], str(state.get("currentPhase", "QUEUED"))
                log = _log_tail(session, state)
                now = (
                    _states(group, build_id, phase, log)
                    if together
                    else {group[0].service: BuildProgress(build_id, phase, log)}
                )
                progress |= now
                if status == "IN_PROGRESS":
                    continue
                del waiting[build_id]
                if status != "SUCCEEDED":
                    report(progress)
                    reason = _reason(state, status)
                    who = next((n for n, p in now.items() if p.phase == "FAILED"), group[0].service)
                    raise BuildFailed(f"{who}: {reason}" if len(builds) > 1 else reason, log)
            report(progress)
            if not waiting:
                return round(time.monotonic() - started)
            if time.monotonic() - started > timeout_s:
                slowest = progress[next(iter(waiting.values()))[0].service]
                raise BuildFailed(
                    f"The build took longer than {timeout_s // 60} minutes.", slowest.log
                )
            time.sleep(poll_s)
    except BaseException:  # one failed, or somebody cancelled: no machine keeps running
        _stop(builder, list(waiting))
        raise


def _stop(builder: Any, build_ids: list[str]) -> None:
    for build_id in build_ids:
        with contextlib.suppress(ClientError):  # it may have ended a moment ago
            builder.stop_build(id=build_id)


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
        return "The build worked but its result could not be stored; the log shows why."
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
