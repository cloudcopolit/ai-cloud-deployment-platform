"""Tests for Phase 4 CI/CD pipeline & hardened Dockerfile generator."""

from __future__ import annotations

import uuid

from cloudpilot_ai.contracts import (
    ArchitecturePlan,
    Component,
    ComponentType,
    CostEstimate,
    CostLine,
    SecurityDesign,
)
from cloudpilot_ai.deployment.cicd_generator import (
    build_cicd_artifact,
    generate_github_actions,
    validate_cicd_artifact,
)


def _sample_plan() -> ArchitecturePlan:
    return ArchitecturePlan(
        source_analysis_id=uuid.uuid4(),
        region="us-east-1",
        components=[
            Component(id="alb", type=ComponentType.ALB, rationale="ALB", config={}),
            Component(
                id="api",
                type=ComponentType.ECS_SERVICE,
                depends_on=["alb"],
                rationale="Fargate API",
                config={},
            ),
        ],
        security=SecurityDesign(
            network_isolation="Private subnets",
            encryption_at_rest=True,
            encryption_in_transit=True,
            secrets_strategy="Secrets Manager",
        ),
        cost=CostEstimate(
            monthly_total=36.5,
            lines=[
                CostLine(
                    component_id="alb",
                    monthly_usd=18.0,
                    basis="ALB",
                    pricing_source="price_table",
                ),
                CostLine(
                    component_id="api",
                    monthly_usd=18.5,
                    basis="Fargate",
                    pricing_source="price_table",
                ),
            ],
            pricing_as_of="2026-09-11",
            confidence=0.9,
        ),
    )


def test_build_all_four_cicd_targets() -> None:
    plan = _sample_plan()
    gh = build_cicd_artifact(plan, target="github_actions", service_name="shop-api")
    assert gh.validation.valid is True
    assert gh.file_path == ".github/workflows/cloudpilot-deploy.yml"
    assert "id-token: write" in gh.content
    assert "environment: production" in gh.content
    assert "amazon-ecr-login" in gh.content

    jk = build_cicd_artifact(plan, target="jenkins", service_name="shop-api")
    assert jk.validation.valid is True
    assert jk.file_path == "Jenkinsfile"
    assert "input message:" in jk.content
    assert "docker push" in jk.content

    gl = build_cicd_artifact(plan, target="gitlab_ci", service_name="shop-api")
    assert gl.validation.valid is True
    assert gl.file_path == ".gitlab-ci.yml"
    assert "when: manual" in gl.content

    df = build_cicd_artifact(plan, target="dockerfile", runtime="python", port=8000)
    assert df.validation.valid is True
    assert df.file_path == "Dockerfile"
    assert "USER appuser" in df.content
    assert "EXPOSE 8000" in df.content


def test_cicd_validator_blocks_hardcoded_secrets_and_root_docker() -> None:
    bad_gh = validate_cicd_artifact(
        "github_actions", "jobs:\n  deploy:\n    env:\n      AWS_KEY: AKIAIOSFODNN7EXAMPLE\n"
    )
    assert bad_gh.valid is False
    assert any("Hardcoded secret" in i for i in bad_gh.issues)

    bad_df = validate_cicd_artifact("dockerfile", "FROM python:3.12-slim\nCMD ['python']\n")
    assert bad_df.valid is False
    assert any("non-root USER" in i for i in bad_df.issues)


def test_github_actions_can_require_staging_before_production() -> None:
    import yaml
    from cloudpilot_ai.deployment.cfn_generator import (
        generate_cfn_template,
        validate_cfn_template,
    )
    from cloudpilot_ai.deployment.tf_generator import generate_tf_template

    plan = _sample_plan()
    tf_hcl = generate_tf_template(plan)
    assert 'variable "deployment_environment"' in tf_hcl
    assert 'variable "image_digest_api"' in tf_hcl

    content = generate_github_actions(plan, service_name="shop-api", include_staging=True)
    parsed = yaml.safe_load(content)
    assert parsed["jobs"]["build"]["environment"] == "build"
    assert parsed["jobs"]["deploy_staging"]["environment"] == "staging"
    assert parsed["jobs"]["deploy"]["environment"] == "production"
    assert parsed["concurrency"]["cancel-in-progress"] is False
    assert "AWS_BUILD_ROLE_ARN" in content
    assert "AWS_STAGING_DEPLOY_ROLE_ARN" in content
    assert "AWS_DEPLOY_ROLE_ARN" in content
    staging_runs = "\n".join(
        step.get("run", "") for step in parsed["jobs"]["deploy_staging"]["steps"]
    )
    prod_runs = "\n".join(step.get("run", "") for step in parsed["jobs"]["deploy"]["steps"])
    assert "deployment_environment=staging" in staging_runs
    assert "deployment_environment=production" in prod_runs
    assert "STAGING_HEALTH_URL is required" in staging_runs
    assert "PRODUCTION_HEALTH_URL is required" in prod_runs
    assert "image_digest_api=${{ needs.build.outputs.image_digest }}" in staging_runs
    assert "image_digest_api=${{ needs.build.outputs.image_digest }}" in prod_runs
    assert "PREVIOUS_STAGING_IMAGE_DIGEST" in content
    assert "PREVIOUS_PRODUCTION_IMAGE_DIGEST" in content
    assert "image_digest_api=$PREVIOUS_IMAGE_DIGEST" in staging_runs
    assert "aws ecs wait services-stable" in staging_runs
    assert "workspace select -or-create staging" in staging_runs
    assert "workspace select -or-create production" in prod_runs
    assert "if: failure()" in content
    assert "continue-on-error" not in content
    assert validate_cicd_artifact("github_actions", content).valid is True

    # Non-HTTP workloads can explicitly opt out of HTTP health checks
    no_http = generate_github_actions(
        plan, service_name="shop-api", include_staging=True, health_check_mode="none"
    )
    assert "HEALTH_URL" not in no_http
    assert validate_cicd_artifact("github_actions", no_http).valid is True

    cfn_plan = _sample_plan()
    cfn_plan.components.insert(
        0, Component(id="vpc", type=ComponentType.VPC, rationale="VPC", config={})
    )
    cfn_yaml = generate_cfn_template(cfn_plan)
    assert validate_cfn_template(cfn_yaml).valid is True
    assert "ApiImageDigest:" in cfn_yaml
    assert "UseApiImageDigest:" in cfn_yaml

    cfn_workflow = generate_github_actions(
        plan, service_name="shop-api", iac_tool="cloudformation", include_staging=True
    )
    cfn_parsed = yaml.safe_load(cfn_workflow)
    cfn_staging_runs = "\n".join(
        step.get("run", "") for step in cfn_parsed["jobs"]["deploy_staging"]["steps"]
    )
    cfn_prod_runs = "\n".join(step.get("run", "") for step in cfn_parsed["jobs"]["deploy"]["steps"])
    assert "--stack-name shop-api-staging-stack" in cfn_staging_runs
    assert "--stack-name shop-api-production-stack" in cfn_prod_runs
    assert "Environment=staging" in cfn_staging_runs
    assert "Environment=production" in cfn_prod_runs
    assert "ApiImageDigest=${{ needs.build.outputs.image_digest }}" in cfn_staging_runs
    assert "ApiImageDigest=${{ needs.build.outputs.image_digest }}" in cfn_prod_runs
    assert "ApiImageDigest=$PREVIOUS_IMAGE_DIGEST" in cfn_staging_runs
    assert "ApiImageDigest=$PREVIOUS_IMAGE_DIGEST" in cfn_prod_runs
    assert validate_cicd_artifact("github_actions", cfn_workflow).valid is True


def test_github_actions_staging_guards_and_arm64_qemu() -> None:
    import pytest

    arm_plan = _sample_plan()
    arm_plan.components[1].config["cpu_architecture"] = "ARM64"
    direct = generate_github_actions(arm_plan, service_name="shop-api", include_staging=False)
    staged = generate_github_actions(arm_plan, service_name="shop-api", include_staging=True)
    assert "docker/setup-qemu-action@v3" in direct
    assert "docker/setup-qemu-action@v3" in staged

    multi_plan = _sample_plan()
    multi_plan.components.append(
        Component(
            id="worker",
            type=ComponentType.ECS_SERVICE,
            rationale="Background worker",
            config={},
        )
    )
    with pytest.raises(ValueError, match="one ECS image repository"):
        generate_github_actions(multi_plan, service_name="shop-api", include_staging=True)

    lambda_plan = ArchitecturePlan(
        source_analysis_id=uuid.uuid4(),
        region="us-east-1",
        components=[
            Component(id="fn", type=ComponentType.LAMBDA, rationale="Serverless API", config={})
        ],
        security=_sample_plan().security,
        cost=CostEstimate(
            monthly_total=5.0,
            lines=[
                CostLine(
                    component_id="fn",
                    monthly_usd=5.0,
                    basis="Lambda",
                    pricing_source="price_table",
                )
            ],
            pricing_as_of="2026-09-11",
            confidence=0.9,
        ),
    )
    with pytest.raises(ValueError, match="at least one ECS service"):
        generate_github_actions(lambda_plan, service_name="shop-fn", include_staging=True)
