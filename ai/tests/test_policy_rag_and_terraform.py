"""Tests for AWS Well-Architected & Terraform Policy RAG and Terraform HCL generator."""

from __future__ import annotations

from uuid import uuid4

from cloudpilot_ai.architecture import edit_architecture_turn, recommend_architecture
from cloudpilot_ai.aws.policy_rag import retrieve_policies
from cloudpilot_ai.contracts import (
    AnalysisMeta,
    AnalysisReport,
    DataStore,
    DeploymentRecommendation,
    DetectedService,
    RepositoryRef,
    ServiceType,
    WorkloadProfile,
)
from cloudpilot_ai.deployment import (
    build_terraform_artifact,
    generate_tf_template,
    validate_tf_template,
)


def _report(method: str = "container", stores: list[str] | None = None) -> AnalysisReport:
    return AnalysisReport(
        repository=RepositoryRef(owner="acme", name="app", branch="main", commit_sha="d" * 40),
        summary="Test app",
        overall_confidence=0.9,
        services=[
            DetectedService(
                name="api",
                service_type=ServiceType.API,
                language="python",
                port=8000,
                has_dockerfile=True,
                confidence=0.95,
            )
        ],
        data_stores=[
            DataStore(engine=e, inferred_from="compose.yaml", confidence=0.95)  # type: ignore[arg-type]
            for e in (stores if stores is not None else ["postgresql"])
        ],
        recommendation=DeploymentRecommendation(
            method=method,  # type: ignore[arg-type]
            reasoning="Recommended",
            services=["api"],
            automated_by_cloudpilot=True,
            confidence=0.95,
        ),
        meta=AnalysisMeta(
            analyzer_version="2.0.0", files_scanned=10, files_skipped=0, duration_ms=5
        ),
    )


def test_policy_rag_retrieves_grounded_waf_and_terraform_docs() -> None:
    wp_ha = WorkloadProfile(expected_users=10_000, region="eu-west-1", availability_target=99.99)
    plan = recommend_architecture(_report(), source_analysis_id=uuid4(), workload_profile=wp_ha)
    assert any("[WAF-" in a.statement or "[TF-" in a.statement for a in plan.assumptions)

    ha_policies = retrieve_policies(plan.components, workload_profile=wp_ha, query="multi_az")
    assert any(p.policy_id == "WAF-REL-01" for p in ha_policies)

    turn = edit_architecture_turn(plan, chat_message="switch the DB to Aurora")
    assert any(line.startswith("Policy [") for line in turn.diff_summary)


def test_terraform_hcl_generation_and_validation_across_archetypes() -> None:
    # 1. Container managed + external
    cplan = recommend_architecture(
        _report(),
        source_analysis_id=uuid4(),
        workload_profile=WorkloadProfile(expected_users=10_000, region="eu-west-1"),
    )
    art = build_terraform_artifact(cplan, network_mode="managed")
    assert art.format == "terraform"
    assert art.validation.valid
    assert 'resource "aws_vpc" "main"' in art.template_yaml
    assert 'resource "aws_ecs_service"' in art.template_yaml
    assert any("terraform apply" in cmd for cmd in art.deploy_commands)

    ext_hcl = generate_tf_template(cplan, network_mode="external")
    assert 'variable "existing_vpc_id"' in ext_hcl
    assert 'resource "aws_vpc"' not in ext_hcl
    assert validate_tf_template(ext_hcl).valid

    # 2. Static site
    splan = recommend_architecture(_report("static_site", stores=[]), source_analysis_id=uuid4())
    shcl = generate_tf_template(splan)
    assert 'resource "aws_s3_bucket"' in shcl
    assert 'resource "aws_cloudfront_distribution"' in shcl
    assert validate_tf_template(shcl).valid

    # 3. Serverless
    sls_plan = recommend_architecture(
        _report("serverless", stores=["dynamodb"]),
        source_analysis_id=uuid4(),
        workload_profile=WorkloadProfile(expected_users=500, region="us-east-1"),
    )
    sls_hcl = generate_tf_template(sls_plan)
    assert 'resource "aws_lambda_function"' in sls_hcl
    assert 'resource "aws_dynamodb_table"' in sls_hcl
    assert validate_tf_template(sls_hcl).valid

    # 4. Invalid HCL rejected
    bad = validate_tf_template('resource "aws_s3_bucket" "b" {')
    assert not bad.valid
    assert any(i.code in {"TF_MISSING_PROVIDER", "TF_UNBALANCED_BRACES"} for i in bad.issues)
