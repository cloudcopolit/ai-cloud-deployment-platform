"""What to build, decided before anything is fetched: the commit, the Dockerfiles and the public
build arguments. The same recipe always gives the same tag, so a result that exists already is
reused instead of built again (build once, promote everywhere)."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from typing import Any

from cloudpilot_ai.contracts import AnalysisReport, ArchitecturePlan, Component, ComponentType
from cloudpilot_ai.deployment.stack_inputs import (
    image_owner,
    is_one_of_many,
    pairs,
    part,
    parts,
)

from app.core.errors import BadRequest


def recipe_for(
    report: AnalysisReport,
    service_name: str,
    *,
    commit_sha: str,
    variables: Mapping[str, str],
    output: str = "image",
) -> dict[str, Any]:
    """JSON kept with the deployment. ``files`` are written into the archive before the build."""
    service = next((s for s in report.services if s.name == service_name), None)
    if service is None:
        raise BadRequest(f"The analysis has no service named {service_name}.")
    root = service.path.strip("/") if service.path not in {"", "."} else "."
    generated = next((d for d in report.dockerfiles if d.service == service.name), None)
    files: dict[str, str] = {}
    arguments: dict[str, str] = {}
    if service.has_dockerfile:
        dockerfile = str(service.metadata.get("dockerfile") or "Dockerfile")
        # built from what its author says, or from the folder it lives in
        folder = dockerfile.rsplit("/", 1)[0] if "/" in dockerfile else "."
        context = str(service.metadata.get("build_context") or folder)
    elif generated is not None:
        prefix = "" if root == "." else f"{root}/"
        dockerfile, context = f"{prefix}Dockerfile", generated.context or root
        # what a build from another folder leaves out stands in a file named after the Dockerfile
        ignore = f"{prefix}.dockerignore" if context == root else f"{dockerfile}.dockerignore"
        files = {dockerfile: generated.dockerfile, ignore: generated.dockerignore}
        arguments = {n: variables[n] for n in generated.build_args if n in variables}
    else:
        raise BadRequest(f"Service {service_name} has no Dockerfile to build.")
    recipe = {
        "service": service.name,
        "output": output,
        "commit_sha": commit_sha,
        "context": context,
        "dockerfile": dockerfile,
        "files": files,
        "build_args": arguments,
    }
    return {**recipe, "tag": f"{commit_sha[:12]}-{_digest(recipe)[:12]}"}


OURS = ".cloudpilot"  # folder of the archive for what CloudPilot adds


def recipe_of(component: Component, *, commit_sha: str) -> dict[str, Any]:
    """Of a container of an application of many: its design says how its image is made. An image of
    somebody else is copied as well, so that a release starts from the customer's own registry and
    never meets a tag that moved."""
    config = component.config
    name = component.id
    files: dict[str, str] = {}
    dockerfile, context = config.get("dockerfile"), str(config.get("context") or ".")
    if config.get("image"):
        dockerfile, context = f"{OURS}/{name}.Dockerfile", "."
        files = {dockerfile: f"FROM {config['image']}\n"}
    if not dockerfile:
        raise BadRequest(f"{name} has no Dockerfile to build.")
    recipe = {
        "service": name,
        "output": "image",
        "commit_sha": commit_sha,
        "context": context,
        "dockerfile": str(dockerfile),
        "target": config.get("target"),
        "files": files,
        # files of the repository that Compose lays into the container: path, and where they go
        "lay": pairs(config.get("files"), ":"),
        "build_args": pairs(config.get("build_args")),
    }
    if _never_moves(str(config.get("image") or "")) and not recipe["lay"]:
        # the same version for every commit, so it is copied once
        same = {key: value for key, value in recipe.items() if key not in {"commit_sha", "service"}}
        return {**recipe, "tag": f"copy-{_digest({**same, 'files': sorted(files.values())})[:24]}"}
    return {**recipe, "tag": f"{commit_sha[:12]}-{_digest(recipe)[:12]}"}


def _never_moves(image: str) -> bool:
    """A digest, or a tag with a full version: 3.9.1, and neither 3 nor latest."""
    tag = image.rsplit("/", 1)[-1].partition(":")[2]
    return "@sha256:" in image or bool(re.search(r"\d+\.\d+\.\d+", tag))


def recipes_for(
    report: AnalysisReport,
    plan: ArchitecturePlan,
    *,
    commit_sha: str,
    variables: Mapping[str, str],
) -> list[dict[str, Any]]:
    """One recipe per image, however many containers run it, and one for the site."""
    services = parts(plan, ComponentType.ECS_SERVICE)
    if any(is_one_of_many(c) for c in services):
        wanted = {image_owner(c) for c in services}
        return [recipe_of(c, commit_sha=commit_sha) for c in services if c.id in wanted]
    owners = {image_owner(c): "image" for c in services}
    if site := part(plan, ComponentType.S3):
        owners[str(site.serves_service)] = "site"
    return [
        recipe_for(report, name, commit_sha=commit_sha, variables=variables, output=output)
        for name, output in owners.items()
    ]


def _digest(value: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def release_commands(plan: ArchitecturePlan) -> list[dict[str, str]]:
    """Run once before each release, for example database migrations."""
    return [
        {"service": c.id, "command": str(c.config["release_command"])}
        for c in parts(plan, ComponentType.ECS_SERVICE)
        if c.config.get("release_command")
    ]
