"""Deterministic Dockerfile generation: repository facts -> BuildPlan -> text -> policy checks.

No network, no clock, no randomness and no model call: the same repository always gives the same
bytes. A service ends in exactly one of three ways: a Dockerfile, one question, or a reason."""

from __future__ import annotations

from collections.abc import Mapping

from pydantic import ValidationError

from cloudpilot_ai.contracts import GeneratedDockerfile
from cloudpilot_ai.deployment.dockerfile.catalog import Catalog, load_catalog
from cloudpilot_ai.deployment.dockerfile.context import Context
from cloudpilot_ai.deployment.dockerfile.model import (
    BuildArg,
    BuildPlan,
    GenerationOutcome,
    NeedsAnswer,
    Unsupported,
)
from cloudpilot_ai.deployment.dockerfile.providers import PROVIDERS
from cloudpilot_ai.deployment.dockerfile.render import render, render_dockerignore
from cloudpilot_ai.deployment.dockerfile.repo import RepoView, ServiceInput
from cloudpilot_ai.deployment.dockerfile.validate import check_policy

__all__ = [
    "BuildPlan",
    "GenerationOutcome",
    "RepoView",
    "ServiceInput",
    "generate",
]


def generate(
    repo: RepoView,
    service: ServiceInput,
    *,
    answers: Mapping[str, str] | None = None,
    catalog: Catalog | None = None,
) -> GenerationOutcome:
    """Write a Dockerfile for one service. ``answers`` maps question keys to the user's replies."""
    catalog = catalog or load_catalog()
    provider = next((p for p in PROVIDERS if p.matches(repo, service)), None)
    if provider is None:
        stack = service.framework or service.language or "This stack"
        return GenerationOutcome(
            unsupported=f"{stack} services are not built automatically yet; add a Dockerfile."
        )
    ctx = Context(repo=repo, service=service, catalog=catalog, answers=answers or {})
    try:
        plan = provider.plan(ctx)
    except NeedsAnswer as missing:
        return GenerationOutcome(question=missing.question)
    except Unsupported as reason:
        return GenerationOutcome(unsupported=str(reason))
    except ValidationError:
        return GenerationOutcome(
            unsupported="A file name or command has characters that are not safe in a Dockerfile."
        )
    dockerfile, dockerignore = render(plan), render_dockerignore(plan)
    issues = check_policy(dockerfile, dockerignore, ctx.sent, catalog, plan.port)
    if issues:
        found = "; ".join(f"{i.code}: {i.message}" for i in issues[:3])
        return GenerationOutcome(unsupported=f"The Dockerfile failed its checks. {found}"[:500])
    return GenerationOutcome(
        plan=plan,
        generated=GeneratedDockerfile(
            service=service.name,
            path=service.root,
            context=ctx.sent.root if ctx.workspace else None,
            provider=plan.provider,
            dockerfile=dockerfile,
            dockerignore=dockerignore,
            plan_hash=plan.digest(),
            port=plan.port,
            release_command=plan.release_command,
            build_args=[
                step.name
                for stage in plan.stages
                for step in stage.steps
                if isinstance(step, BuildArg)
            ],
            facts=ctx.facts,
            assumptions=ctx.assumptions,
        ),
    )
