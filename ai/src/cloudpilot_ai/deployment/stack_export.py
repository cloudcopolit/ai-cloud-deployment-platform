"""The way out: everything a customer needs to run their environment without CloudPilot. It is the
same public OpenTofu stack CloudPilot runs, with the variables of the plan, so leaving never means
rewriting the infrastructure."""

from __future__ import annotations

import json
from typing import Any

from cloudpilot_ai.architecture.presets import ENGINE_VERSIONS, PRESETS
from cloudpilot_ai.automation import WEB_APP
from cloudpilot_ai.contracts import ArchitecturePlan, ComponentType
from cloudpilot_ai.deployment.cfn_generator import DeploymentArtifact, TemplateValidationResult

REPOSITORY = "https://github.com/cloudcopolit/ai-cloud-deployment-platform.git"
STACK_PATH = "infrastructure/opentofu/stacks/web-app"
VARIABLES_FILE = "app.auto.tfvars.json"
IMAGE_TO_FILL_IN = "<registry>/<image>@sha256:<digest>"


def stack_variables(plan: ArchitecturePlan) -> dict[str, Any]:
    """Values for the smallest size; the environment's settings page shows what each one does."""
    size = PRESETS["development"]
    service = next(c for c in plan.components if c.type is ComponentType.ECS_SERVICE)
    database = next((c for c in plan.components if c.type is ComponentType.RDS), None)
    values: dict[str, Any] = {
        "environment_id": str(plan.source_analysis_id),
        "name_prefix": f"cp-{plan.source_analysis_id.hex[:8]}",
        "region": plan.region,
        "image": IMAGE_TO_FILL_IN,
        "container_port": service.config["container_port"],
        "health_path": service.config["health_path"],
        "environment": {},
        "cpu": size.cpu,
        "memory": size.memory,
        "min_tasks": size.min_tasks,
        "max_tasks": size.max_tasks,
        "allowed_cidrs": [],
        "log_retention_days": size.log_days,
        "database": None,
    }
    if database is not None:
        engine = str(database.config["engine"])
        values["database"] = {
            "engine": engine,
            "engine_version": ENGINE_VERSIONS[engine],
            "instance_class": size.database_class,
            "storage_gb": size.storage_gb,
            "max_storage_gb": size.max_storage_gb,
            "multi_az": size.multi_az,
            "backup_days": size.backup_days,
            "final_snapshot": size.final_snapshot,
            "require_tls": False,
        }
    return values


def build_stack_artifact(
    plan: ArchitecturePlan, *, stack_name: str = "cloudpilot-app"
) -> DeploymentArtifact:
    if plan.archetype != WEB_APP:
        raise ValueError(f"no stack for the archetype {plan.archetype}")
    return DeploymentArtifact(
        format="opentofu",
        stack_name=stack_name,
        region=plan.region,
        template_yaml=json.dumps(stack_variables(plan), indent=2) + "\n",
        validation=TemplateValidationResult(valid=True, format="opentofu"),
        deploy_commands=[
            f"git clone --depth 1 {REPOSITORY} cloudpilot",
            f"cp {VARIABLES_FILE} cloudpilot/{STACK_PATH}/",
            f"cd cloudpilot/{STACK_PATH}",
            f"tofu init -backend-config=bucket=<state bucket> -backend-config=key={stack_name}"
            f".tfstate -backend-config=region={plan.region}",
            "tofu plan -out=plan.tfplan",
            "tofu apply plan.tfplan",
            f"aws ecs update-service --region {plan.region} --cluster $(tofu output -raw "
            "cluster_name) --service $(tofu output -raw service_name) --task-definition "
            "$(tofu output -raw task_definition_arn) --desired-count 1",
        ],
    )
