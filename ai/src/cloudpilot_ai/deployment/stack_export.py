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
from cloudpilot_ai.deployment.stack_inputs import containers, part

REPOSITORY = "https://github.com/cloudcopolit/ai-cloud-deployment-platform.git"
STACK_PATH = "infrastructure/opentofu/stacks/web-app"
VARIABLES_FILE = "app.auto.tfvars.json"
IMAGE_TO_FILL_IN = "<registry>/<image>@sha256:<digest>"
SITE_TO_FILL_IN = {"bucket": "<bucket with the files>", "release": "<folder>", "spa": True}


def stack_variables(plan: ArchitecturePlan) -> dict[str, Any]:
    """Values for the smallest size; the environment's settings page shows what each one does."""
    size = PRESETS["development"]
    values: dict[str, Any] = {
        "environment_id": str(plan.source_analysis_id),
        "name_prefix": f"cp-{plan.source_analysis_id.hex[:8]}",
        "region": plan.region,
        "services": {
            name: {
                "image": IMAGE_TO_FILL_IN,
                **settings,
                "cpu": size.cpu,
                "memory": size.memory,
                "min_tasks": size.min_tasks,
                "max_tasks": size.max_tasks,
            }
            for name, settings in containers(plan).items()
        },
        "site": SITE_TO_FILL_IN if part(plan, ComponentType.S3) else None,
        "environment": {},
        "allowed_cidrs": [],
        "log_retention_days": size.log_days,
        "database": None,
        "cache": {"node_type": size.cache_node, "standby": size.cache_standby}
        if part(plan, ComponentType.ELASTICACHE)
        else None,
    }
    if database := part(plan, ComponentType.RDS):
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
            *(
                f"aws ecs update-service --region {plan.region} --cluster $(tofu output -raw "
                f"cluster_name) --service cp-{plan.source_analysis_id.hex[:8]}-{name} "
                f"--task-definition cp-{plan.source_analysis_id.hex[:8]}-{name} --desired-count 1"
                for name in containers(plan)
            ),
        ],
    )
