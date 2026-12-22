"""What one environment gets: the variables of the web-app stack, from the analyzed service, the
environment's settings and its variables. Pure functions; nothing here calls AWS."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from cloudpilot_ai.architecture.presets import ENGINE_VERSIONS

from app.models import AWSAccount, Environment, EnvironmentDomain, EnvironmentVariable, Project
from app.modules.environments.settings import EnvironmentSettings

# Values that belong to a release; a rollback brings them back together with its image.
RELEASE_VARIABLES = ("image", "container_port", "health_path", "environment", "app_secret")


def component(plan: dict[str, Any], kind: str) -> dict[str, Any] | None:
    found: list[dict[str, Any]] = [c for c in plan.get("components", []) if c.get("type") == kind]
    return found[0] if len(found) == 1 else None


def _database(plan: dict[str, Any], settings: EnvironmentSettings) -> dict[str, Any] | None:
    planned = component(plan, "rds")
    if planned is None:
        return None
    engine = str(planned["config"]["engine"])
    version = str(planned["config"].get("engine_version") or ENGINE_VERSIONS[engine])
    return {"engine": engine, "engine_version": version, **settings.database.model_dump()}


def plain_values(variables: Sequence[EnvironmentVariable]) -> dict[str, str]:
    return {v.name: v.plain_value or "" for v in variables if v.kind == "plain"}


def stack_variables(
    *,
    plan: dict[str, Any],
    settings: EnvironmentSettings,
    environment: Environment,
    project: Project,
    account: AWSAccount,
    variables: Sequence[EnvironmentVariable],
    domain: EnvironmentDomain | None,
    platform_cidrs: Sequence[str],
    image: str | None,
) -> dict[str, Any]:
    """Input of the stack. ``image`` is filled in after the build when it is not known yet."""
    service = component(plan, "ecs_service")
    assert service is not None  # noqa: S101 - the preflight checked it
    secrets = [v.name for v in variables if v.kind == "secret"]
    private = settings.access == "private"
    return {
        "environment_id": str(environment.id),
        "name_prefix": f"cp-{environment.id.hex[:8]}",
        "region": account.default_region,
        "permissions_boundary_arn": account.boundary_arn,
        "tags": {
            "cloudpilot:team-id": str(project.team_id),
            "cloudpilot:project-id": str(project.id),
            "cloudpilot:environment": environment.name,
        },
        "image": image,
        "container_port": int(service["config"]["container_port"]),
        "health_path": str(service["config"]["health_path"]),
        "environment": plain_values(variables),
        "app_secret": {
            "arn": environment.secret_arn,
            "version_id": environment.secret_version_id,
            "names": secrets,
        }
        if secrets
        else None,
        "cpu": settings.cpu,
        "memory": settings.memory,
        "min_tasks": settings.min_tasks,
        "max_tasks": settings.max_tasks,
        # CloudPilot's own address is on the list so it can check the health of a private one
        "allowed_cidrs": sorted({*settings.allowed_cidrs, *platform_cidrs}) if private else [],
        "egress_ports": settings.egress_ports,
        "domain": {"name": domain.name, "certificate_arn": domain.certificate_arn}
        if domain is not None and domain.status == "ISSUED"
        else None,
        "database": _database(plan, settings),
        "log_retention_days": settings.log_days,
    }
