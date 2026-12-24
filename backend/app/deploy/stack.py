"""What one environment gets: the variables of the web-app stack, from the design, the
environment's settings and its variables. Pure functions; nothing here calls AWS."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from cloudpilot_ai.architecture.presets import ENGINE_VERSIONS, MOST_ADDRESSES
from cloudpilot_ai.contracts import ArchitecturePlan, ComponentType
from cloudpilot_ai.deployment.stack_inputs import (
    containers,
    image_owner,
    is_one_of_many,
    part,
    parts,
    runs_alone,
    words,
)

from app.core.config import settings as platform
from app.deploy.wiring import wire
from app.models import AWSAccount, Environment, EnvironmentDomain, EnvironmentVariable, Project
from app.modules.environments.settings import EnvironmentSettings

# Values that belong to a release; a rollback brings them back together with its images. Sizes,
# access, the domain and the data stores are the environment's own and stay as they are today.
RELEASE_VARIABLES = ("environment", "app_secret", "site")
RELEASE_FIELDS = (
    "image",
    "port",
    "path",
    "strip_path",
    "health_path",
    "health_known",
    "command",
    "entrypoint",
    "health_command",
    "environment",
    "secrets",
    "seen_as",
    "ports",
    "folders",
)


def _database(plan: ArchitecturePlan, settings: EnvironmentSettings) -> dict[str, Any] | None:
    planned = part(plan, ComponentType.RDS)
    if planned is None:
        return None
    engine = str(planned.config["engine"])
    version = str(planned.config.get("engine_version") or ENGINE_VERSIONS[engine])
    return {"engine": engine, "engine_version": version, **settings.database.model_dump()}


def plain_values(variables: Sequence[EnvironmentVariable]) -> dict[str, str]:
    return {v.name: v.plain_value or "" for v in variables if v.kind == "plain"}


def _services(
    plan: ArchitecturePlan,
    settings: EnvironmentSettings,
    images: Mapping[str, str],
    variables: Sequence[EnvironmentVariable],
) -> dict[str, dict[str, Any]]:
    components = {c.id: c for c in parts(plan, ComponentType.ECS_SERVICE)}
    inputs = wire(plan, containers(plan), variables)
    found = {}
    for name, component in components.items():
        config, least = component.config, None
        if is_one_of_many(component):
            least = (int(str(config["cpu"])), int(str(config["memory"])))
        size = settings.size_of(name, worker=runs_alone(component), least=least)
        found[name] = {
            **inputs[name],
            "image": images.get(image_owner(component)),
            **size.model_dump(),
        }
    return found


def _alarms(wanted: EnvironmentSettings) -> dict[str, Any] | None:
    if not wanted.alerts.resources:
        return None
    limits = wanted.alerts.model_dump(include={"cpu_percent", "memory_percent", "errors_percent"})
    return {"endpoint": f"{platform.api_url}/webhooks/aws-alarms", **limits}


def stack_variables(
    *,
    plan: ArchitecturePlan,
    settings: EnvironmentSettings,
    environment: Environment,
    secrets: Environment,
    project: Project,
    account: AWSAccount,
    variables: Sequence[EnvironmentVariable],
    domain: EnvironmentDomain | None,
    platform_cidrs: Sequence[str],
    images: Mapping[str, str],
    site: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Input of the stack. ``secrets`` is the environment whose secret it reads. ``images`` and
    ``site`` are filled in after the build when they are not known yet."""
    names = [v.name for v in variables if v.kind == "secret"]
    private = settings.access == "private"
    services = _services(plan, settings, images, variables)
    many = any(service.get("wired") for service in services.values())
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
        "services": services,
        "site": dict(site) if site else None,
        # each container of many is told its own part of them
        "environment": plain_values(variables) if services and not many else {},
        "app_secret": {
            "arn": secrets.secret_arn,
            "version_id": secrets.secret_version_id,
            "names": names,
        }
        if names and services
        else None,
        # CloudPilot's own address is on the list so it can check the health of a private one
        "allowed_cidrs": sorted({*settings.allowed_cidrs, *platform_cidrs}) if private else [],
        "egress_ports": settings.egress_ports,
        "domain": {"name": domain.name, "certificate_arn": domain.certificate_arn}
        if domain is not None and domain.status == "ISSUED"
        else None,
        "database": _database(plan, settings),
        "cache": settings.cache.model_dump() if part(plan, ComponentType.ELASTICACHE) else None,
        "log_retention_days": settings.log_days,
        "alarms": _alarms(settings),
        **_shared(plan, settings, services),
        # a network of its own that nobody else gets into, unless a place is found (sharing.py)
        "inside": None,
        "doors": 0,
    }


def _shared(
    plan: ArchitecturePlan, settings: EnvironmentSettings, services: Mapping[str, Any]
) -> dict[str, Any]:
    """What all containers use together."""
    secrets = part(plan, ComponentType.SECRETS_MANAGER)
    copies = sum(s["min_tasks"] for s in services.values() if not s.get("job"))
    return {
        "random_secrets": words(secrets.config.get("random")) or [] if secrets else [],
        "buckets": {
            str(b.config["name"]): {"public": bool(b.config.get("public"))}
            for b in parts(plan, ComponentType.BUCKET)
        },
        "one_way_out": copies > MOST_ADDRESSES,
        "keep_folders": settings.database.backup_days > 0,
    }


def _of_a_release(service: Mapping[str, Any]) -> dict[str, Any]:
    fields = {field: service[field] for field in RELEASE_FIELDS if field in service}
    return {"health_known": True, **fields}  # releases from before there was a difference


def restored(
    today: dict[str, Any],
    earlier: Mapping[str, Any],
    names: Sequence[str] = RELEASE_VARIABLES,
) -> dict[str, Any]:
    """Today's input with what belongs to an earlier release put back."""
    services = {
        name: {**service, **_of_a_release(earlier["services"][name])}
        if name in earlier["services"]
        else service
        for name, service in today["services"].items()
    }
    return {
        **today,
        "services": services,
        **{name: earlier[name] for name in names},
    }
