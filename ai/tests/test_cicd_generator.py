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
