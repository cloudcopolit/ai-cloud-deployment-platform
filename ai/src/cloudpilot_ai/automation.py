"""What CloudPilot can deploy by itself today. One place, so the analysis never promises more than
the architecture and the deployment deliver."""

from __future__ import annotations

from cloudpilot_ai.contracts import ArchitecturePlan, ComponentType

# Data store found in the repository -> managed engine CloudPilot creates.
MANAGED_DATABASES = {"postgresql": "postgres", "mysql": "mysql"}
# Stores in front of which CloudPilot puts one managed cache; Valkey speaks the Redis protocol.
MANAGED_CACHES = frozenset({"redis"})
# Need no resource of their own: a file the customer chose to keep, or a bucket named by the app.
NO_RESOURCE_NEEDED = frozenset({"sqlite", "s3"})

# The stack (infrastructure/opentofu/stacks/web-app) and the parts it is made of.
WEB_APP = "web-app"
WEB_APP_PARTS = frozenset(
    {
        ComponentType.VPC,
        ComponentType.CLOUDFRONT,
        ComponentType.NLB,
        ComponentType.ECS_SERVICE,
        ComponentType.S3,
        ComponentType.RDS,
        ComponentType.ELASTICACHE,
        ComponentType.SECRETS_MANAGER,
        ComponentType.ECR,
        ComponentType.CLOUDWATCH,
        ComponentType.SERVICE_CONNECT,
        ComponentType.BUCKET,
        ComponentType.EFS,
    }
)


def not_automated(engines: set[str]) -> list[str]:
    """Data stores that would be missing from an automatic deployment."""
    return sorted(engines - MANAGED_DATABASES.keys() - MANAGED_CACHES - NO_RESOURCE_NEEDED)


def unsupported_parts(plan: ArchitecturePlan) -> list[str]:
    """Components of a web-app plan that the stack would leave out, after somebody edited it."""
    kinds = [c.type for c in plan.components]
    extra = {str(kind) for kind in kinds if kind not in WEB_APP_PARTS}
    if any(
        c.type in {ComponentType.ECS_SERVICE, ComponentType.S3} and not c.serves_service
        for c in plan.components
    ):
        extra.add("a service that is not in the repository")
    if ComponentType.ECS_SERVICE not in kinds and ComponentType.S3 not in kinds:
        extra.add("no service")
    for kind, name in (
        (ComponentType.RDS, "another database"),
        (ComponentType.ELASTICACHE, "another cache"),
        (ComponentType.S3, "another site"),
    ):
        if kinds.count(kind) > 1:
            extra.add(name)
    return sorted(extra)
