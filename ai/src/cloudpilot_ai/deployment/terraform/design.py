"""A design as input of the stack: what an environment of the smallest size would get. What only a
person or a release knows stays open: images, secrets, and values nobody could guess."""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping
from typing import Any

from cloudpilot_ai.architecture.presets import ENGINE_VERSIONS, MOST_ADDRESSES, PRESETS, at_least
from cloudpilot_ai.contracts import ArchitecturePlan, ComponentType
from cloudpilot_ai.deployment.stack_inputs import (
    containers,
    is_one_of_many,
    part,
    parts,
    runs_alone,
    words,
)

SITE_TO_FILL_IN = {"bucket": "<bucket with the files>", "release": "<folder>", "spa": True}
_GAP = re.compile(r"\$\{([A-Za-z_]\w*)(-?)\}")


def input_of_design(
    plan: ArchitecturePlan,
    *,
    environment: Mapping[str, str] | None = None,
    secrets: Collection[str] = (),
) -> dict[str, Any]:
    """``environment``: what an application is told that has no description of its containers; an
    empty text is one to fill in. ``secrets``: names whose values belong into Secrets Manager."""
    size = PRESETS["development"]
    own, open_names = dict(environment or {}), set[str]()
    wired_secrets: set[str] = set()
    services: dict[str, Any] = {}
    components = {c.id: c for c in parts(plan, ComponentType.ECS_SERVICE)}
    for name, given in containers(plan).items():
        component = components[name]
        least = None
        if is_one_of_many(component):
            least = (int(str(component.config["cpu"])), int(str(component.config["memory"])))
            told, from_secret, unknown = _wired(given["environment"], secrets)
            given |= {"environment": told, "secrets": from_secret}
            wired_secrets |= set(from_secret.values())
            open_names |= unknown
        cpu, memory = at_least(size.cpu, size.memory, least)
        copies = (1, 1) if runs_alone(component) else (size.min_tasks, size.max_tasks)
        services[name] = {
            **given,
            "cpu": cpu,
            "memory": memory,
            "min_tasks": copies[0],
            "max_tasks": copies[1],
        }
    many = any(is_one_of_many(c) for c in components.values())
    if not many:
        open_names |= {name for name, value in own.items() if not value}
        own = {name: value or f"{{{{SETTING_{name}}}}}" for name, value in own.items()}
    names = sorted(wired_secrets if many else set(secrets))
    database = part(plan, ComponentType.RDS)
    keys = part(plan, ComponentType.SECRETS_MANAGER)
    engine = str(database.config["engine"]) if database else ""
    version = database.config.get("engine_version") if database else None
    copies_together = sum(s["min_tasks"] for s in services.values() if not s.get("job"))
    return {
        "environment_id": str(plan.source_analysis_id),
        "name_prefix": f"cp-{plan.source_analysis_id.hex[:8]}",
        "region": plan.region,
        "services": services,
        "site": SITE_TO_FILL_IN if part(plan, ComponentType.S3) else None,
        "environment": {} if many else own,
        "app_secret": {"names": names} if names and services else None,
        "settings": sorted(open_names) if services else [],
        "log_retention_days": size.log_days,
        "database": {
            "engine": engine,
            "engine_version": str(version or ENGINE_VERSIONS[engine]),
            "instance_class": size.database_class,
            "storage_gb": size.storage_gb,
            "max_storage_gb": size.max_storage_gb,
            "multi_az": size.multi_az,
            "backup_days": size.backup_days,
            "final_snapshot": size.final_snapshot,
            "require_tls": False,
        }
        if database
        else None,
        "cache": {"node_type": size.cache_node, "standby": size.cache_standby}
        if part(plan, ComponentType.ELASTICACHE)
        else None,
        "random_secrets": (words(keys.config.get("random")) or []) if keys else [],
        "buckets": {
            str(b.config["name"]): {"public": bool(b.config.get("public"))}
            for b in parts(plan, ComponentType.BUCKET)
        },
        "one_way_out": copies_together > MOST_ADDRESSES,
        "keep_folders": size.backup_days > 0,
    }


def _wired(
    texts: Mapping[str, str], secrets: Collection[str]
) -> tuple[dict[str, str], dict[str, str], set[str]]:
    """What a container is told, what it reads from the secret, and what stays open."""
    told: dict[str, str] = {}
    from_secret: dict[str, str] = {}
    unknown: set[str] = set()
    for name, text in texts.items():
        gaps = [gap[1] for gap in _GAP.finditer(text)]
        if any(gap in secrets for gap in gaps):
            # a secret inside of a longer text: the whole text has to be the secret
            from_secret[name] = gaps[0] if _GAP.fullmatch(text) else name
            continue
        unknown |= set(gaps)
        told[name] = _GAP.sub(lambda gap: f"{{{{SETTING_{gap[1]}}}}}", text)
    return told, from_secret, unknown
