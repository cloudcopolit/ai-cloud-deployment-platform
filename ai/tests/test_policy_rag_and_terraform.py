"""Tests for AWS Well-Architected & Terraform Policy RAG and Terraform HCL generator."""

from __future__ import annotations

from uuid import uuid4

from cloudpilot_ai.architecture import (
    edit_architecture_turn,
    recommend_architecture,
    recommend_compute_options,
)
from cloudpilot_ai.aws.policy_rag import retrieve_policies
from cloudpilot_ai.contracts import (
    AnalysisMeta,
    AnalysisReport,
    Assumption,
    DataStore,
    DeploymentRecommendation,
    DetectedService,
    Impact,
    RepositoryRef,
    ServiceType,
    WorkloadProfile,
)
from cloudpilot_ai.deployment import (
    build_ansible_artifact,
    build_deployment_artifact,
    build_terraform_artifact,
    generate_tf_template,
    validate_ansible_playbook,
    validate_tf_template,
)
from cloudpilot_ai.verification.architecture_guardrails import verify_architecture_guardrails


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


def test_ansible_playbook_compute_comparison_and_guardrails() -> None:
    # 1. Serverless vs Container advisor
    low_wp = WorkloadProfile(expected_users=400, region="us-east-1")
    low_cmp = recommend_compute_options(_report(stores=[]), workload_profile=low_wp)
    assert low_cmp.recommended_service == "aws_lambda"
    assert "[WAF-COST-01]" in low_cmp.why_better

    high_wp = WorkloadProfile(expected_users=15_000, region="eu-west-1", availability_target=99.99)
    high_cmp = recommend_compute_options(_report(stores=["postgresql"]), workload_profile=high_wp)
    assert high_cmp.recommended_service == "aws_ecs_fargate"
    assert "[SLS-CMP-01]" in high_cmp.why_better

    # 2. Ansible playbook generation + validation
    plan = recommend_architecture(_report(), source_analysis_id=uuid4(), workload_profile=high_wp)
    ans_art = build_ansible_artifact(plan)
    assert ans_art.format == "ansible"
    assert ans_art.validation.valid
    assert "ansible.builtin.apt" in ans_art.template_yaml
    assert "community.general.ufw" in ans_art.template_yaml
    assert not validate_ansible_playbook("not: a_list").valid

    # 3. Anti-hallucination guardrails pass on valid CFN + TF + Ansible
    cfn_art = build_deployment_artifact(plan)
    guard = verify_architecture_guardrails(plan, artifact=cfn_art)
    assert guard.passed
    assert guard.verified_policy_citations

    # 4. Hallucinated policy citation & secret leak blocked
    bad_plan = plan.model_copy(
        update={
            "assumptions": [
                *plan.assumptions,
                Assumption(statement="[FAKE-999-01] Invented policy", impact=Impact.LOW),
            ]
        }
    )
    leaked_art = cfn_art.model_copy(
        update={"template_yaml": cfn_art.template_yaml + "\n# AKIA1234567890ABCDEF\n"}
    )
    bad_guard = verify_architecture_guardrails(bad_plan, artifact=leaked_art)
    assert not bad_guard.passed
    assert any("Hallucinated policy citation" in v for v in bad_guard.violations)
    assert any("hardcoded secret" in v for v in bad_guard.violations)


def test_rag_policy_eval_metrics_meet_thresholds() -> None:
    from eval.eval_rag_policy import run_evaluation

    res = run_evaluation(k=4)
    assert res["retrieval"]["recall@4"] >= 0.85
    assert res["retrieval"]["mrr"] >= 0.65
    assert res["generation_and_grounding"]["citation_grounding_rate"] == 1.0
    assert res["generation_and_grounding"]["adversarial_hallucination_block_rate"] == 1.0
    assert res["generation_and_grounding"]["iac_validity_rate_cfn_tf_ansible"] == 1.0
