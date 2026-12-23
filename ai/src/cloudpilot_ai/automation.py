"""What CloudPilot can deploy by itself today. One place, so the analysis never promises more than
the architecture and the deployment deliver."""

from __future__ import annotations

from cloudpilot_ai.contracts import ArchitecturePlan, ComponentType

# Data store found in the repository -> managed engine CloudPilot creates.
MANAGED_DATABASES = {"postgresql": "postgres", "mysql": "mysql"}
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
        ComponentType.RDS,
        ComponentType.SECRETS_MANAGER,
        ComponentType.ECR,
        ComponentType.CLOUDWATCH,
    }
)


def not_automated(engines: set[str]) -> list[str]:
    """Data stores that would be missing from an automatic deployment."""
    return sorted(engines - MANAGED_DATABASES.keys() - NO_RESOURCE_NEEDED)


def unsupported_parts(plan: ArchitecturePlan) -> list[str]:
    """Components of a web-app plan that the stack would leave out, after somebody edited it."""
    kinds = [c.type for c in plan.components]
    extra = {str(kind) for kind in kinds if kind not in WEB_APP_PARTS}
    if kinds.count(ComponentType.ECS_SERVICE) != 1:
        extra.add("another service" if ComponentType.ECS_SERVICE in kinds else "no service")
    if kinds.count(ComponentType.RDS) > 1:
        extra.add("another database")
    return sorted(extra)
