"""What to build, decided before anything is fetched: the commit, the Dockerfile and the public
build arguments. The same recipe always gives the same image tag, so an image that was already
built is reused instead of built again (build once, promote everywhere)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Any

from cloudpilot_ai.contracts import AnalysisReport

from app.core.errors import BadRequest


def recipe_for(
    report: AnalysisReport, service_name: str, *, commit_sha: str, variables: Mapping[str, str]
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
        # one Dockerfile shared by several services is built from the folder it lives in
        shared = dockerfile.rsplit("/", 1)[0] if "/" in dockerfile else "."
        context = shared if shared != root else root
    elif generated is not None:
        prefix = "" if root == "." else f"{root}/"
        dockerfile, context = f"{prefix}Dockerfile", root
        files = {
            dockerfile: generated.dockerfile,
            f"{prefix}.dockerignore": generated.dockerignore,
        }
        arguments = {n: variables[n] for n in generated.build_args if n in variables}
    else:
        raise BadRequest(f"Service {service_name} has no Dockerfile to build.")
    recipe = {
        "service": service.name,
        "commit_sha": commit_sha,
        "context": context,
        "dockerfile": dockerfile,
        "files": files,
        "build_args": arguments,
    }
    return {**recipe, "tag": f"{commit_sha[:12]}-{_digest(recipe)[:12]}"}


def _digest(value: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def release_command(report: AnalysisReport, service_name: str) -> str | None:
    """Runs once before each release, for example database migrations."""
    generated = next((d for d in report.dockerfiles if d.service == service_name), None)
    return generated.release_command if generated else None
