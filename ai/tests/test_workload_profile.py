"""Tests for WorkloadProfile, regional PriceTable, clarify_workload, and CFN parameters."""

from __future__ import annotations

from uuid import uuid4

from cloudpilot_ai.architecture import (
    ClarificationNeeded,
    clarify_workload,
    load_price_table,
    recommend_architecture,
)
from cloudpilot_ai.contracts import (
    AnalysisMeta,
    AnalysisReport,
    ComponentType,
    DataStore,
    DeploymentRecommendation,
    DetectedService,
    RepositoryRef,
    ServiceType,
    WorkloadProfile,
)
from cloudpilot_ai.deployment import generate_cfn_template, validate_cfn_template


def _report() -> AnalysisReport:
    return AnalysisReport(
        repository=RepositoryRef(owner="acme", name="app", branch="main", commit_sha="c" * 40),
        summary="FastAPI + PostgreSQL",
        overall_confidence=0.9,
        services=[
            DetectedService(
                name="api",
                service_type=ServiceType.API,
                language="python",
                port=8000,
                has_dockerfile=True,
                health_endpoint="/health",
                confidence=0.95,
            )
        ],
        data_stores=[DataStore(engine="postgresql", inferred_from="compose.yaml", confidence=0.95)],
        recommendation=DeploymentRecommendation(
            method="container",
            reasoning="FastAPI container",
            services=["api"],
            automated_by_cloudpilot=True,
            confidence=0.95,
        ),
        meta=AnalysisMeta(
            analyzer_version="2.0.0", files_scanned=10, files_skipped=0, duration_ms=10
        ),
    )


def test_regional_price_table_and_missing_region_fallback() -> None:
    eu = load_price_table("eu-west-1")
    assert eu.region == "eu-west-1"
    assert "aurora_serverless_v2_acu_hour" in eu.items

    # Missing WorkloadProfile -> fallback_baseline
    base_plan = recommend_architecture(_report(), source_analysis_id=uuid4())
    assert all(line.pricing_source == "fallback_baseline" for line in base_plan.cost.lines)

    # ap-southeast-1 now has a real price table
    ap_wp = WorkloadProfile(expected_users=5000, region="ap-southeast-1")
    ap_plan = recommend_architecture(_report(), source_analysis_id=uuid4(), workload_profile=ap_wp)
    assert any(line.pricing_source == "price_table" for line in ap_plan.cost.lines)

    # Unfetched region (sa-east-1) -> transparent fallback + Assumption
    sa_wp = WorkloadProfile(expected_users=5000, region="sa-east-1")
    sa_plan = recommend_architecture(_report(), source_analysis_id=uuid4(), workload_profile=sa_wp)
    assert all(line.pricing_source == "fallback" for line in sa_plan.cost.lines)
    assert any("sa-east-1" in a.statement for a in sa_plan.assumptions)


def test_workload_parameterized_instance_selection_and_cfn_params() -> None:
    # 1. <1K users -> Lambda + DynamoDB
    small_wp = WorkloadProfile(
        expected_users=500, region="us-east-1", avg_requests_per_user_per_day=20
    )
    small_plan = recommend_architecture(
        _report(), source_analysis_id=uuid4(), workload_profile=small_wp
    )
    types_small = {c.type for c in small_plan.components}
    assert ComponentType.LAMBDA in types_small
    assert any(c.config.get("kind") == "dynamodb" for c in small_plan.components)

    # 2. 10K users + 3x peak + 99.99% SLA + eu-west-1 -> container + MultiAZ RDS + CFN params
    med_wp = WorkloadProfile(
        expected_users=10_000,
        peak_to_avg_ratio=3.0,
        region="eu-west-1",
        monthly_data_growth_gb=20.0,
        availability_target=99.99,
    )
    med_plan = recommend_architecture(
        _report(), source_analysis_id=uuid4(), workload_profile=med_wp
    )
    ecs = next(c for c in med_plan.components if c.type == ComponentType.ECS_SERVICE)
    assert ecs.config["min_capacity"] == 1
    assert ecs.config["max_capacity"] == 3
    cfn_yaml = generate_cfn_template(med_plan)
    assert "MinCapacity:" in cfn_yaml
    assert "MaxCapacity:" in cfn_yaml
    assert "DBInstanceClass:" in cfn_yaml
    assert "MultiAZ:" in cfn_yaml
    assert validate_cfn_template(cfn_yaml).valid

    # 3. >50K users -> db.t4g.medium + read_replica + ElastiCache Redis
    big_wp = WorkloadProfile(expected_users=80_000, peak_to_avg_ratio=5.0, region="us-east-1")
    big_plan = recommend_architecture(
        _report(), source_analysis_id=uuid4(), workload_profile=big_wp
    )
    rds = next(c for c in big_plan.components if c.type == ComponentType.RDS)
    assert rds.config["instance_class"] == "db.t4g.medium"
    assert rds.config["read_replica"] is True
    assert any(c.type == ComponentType.ELASTICACHE for c in big_plan.components)
    assert big_plan.cost.monthly_total > med_plan.cost.monthly_total


def test_clarify_workload_elicitation() -> None:
    need = clarify_workload("I want to deploy my FastAPI app on AWS")
    assert isinstance(need, ClarificationNeeded)
    assert 2 <= len(need.questions) <= 3

    wp = clarify_workload(["10K users, 3x peak", "Deploy to eu-west-1 with 99.99% SLA"])
    assert isinstance(wp, WorkloadProfile)
    assert wp.expected_users == 10_000
    assert wp.region == "eu-west-1"
    assert wp.availability_target == 99.99
    assert wp.peak_to_avg_ratio == 3.0


def test_fargate_cpu_memory_calculated_from_runtime_role_stack_and_load() -> None:
    from cloudpilot_ai.contracts import Dependency, Framework

    # TypeScript worker with heavy stack (like langfuse-worker) -> 1024 CPU / 2048 MiB
    ts_worker_report = AnalysisReport(
        repository=RepositoryRef(
            owner="langfuse", name="langfuse", branch="main", commit_sha="a" * 40
        ),
        summary="TypeScript web + worker with Prisma, BullMQ, PostgreSQL",
        overall_confidence=0.9,
        frameworks=[Framework(name="next", confidence=0.95)],
        dependencies=[
            Dependency(name="prisma", ecosystem="npm", manifest_path="package.json"),
            Dependency(name="bullmq", ecosystem="npm", manifest_path="package.json"),
        ],
        services=[
            DetectedService(
                name="langfuse-worker",
                service_type=ServiceType.WORKER,
                language="typescript",
                port=3030,
                has_dockerfile=True,
                confidence=0.95,
            )
        ],
        data_stores=[DataStore(engine="postgresql", inferred_from="compose.yaml", confidence=0.95)],
        recommendation=DeploymentRecommendation(
            method="container",
            reasoning="Containerized worker",
            services=["langfuse-worker"],
            automated_by_cloudpilot=False,
            confidence=0.95,
        ),
        meta=AnalysisMeta(
            analyzer_version="2.0.0", files_scanned=20, files_skipped=0, duration_ms=10
        ),
    )
    wp = WorkloadProfile(expected_users=10_000, peak_to_avg_ratio=5.0, region="us-east-1")
    plan = recommend_architecture(ts_worker_report, source_analysis_id=uuid4(), workload_profile=wp)
    ecs = next(c for c in plan.components if c.type == ComponentType.ECS_SERVICE)
    assert ecs.config["cpu"] == 1024
    assert ecs.config["memory"] == 2048
    assert "1024 CPU" in ecs.rationale
    assert "worker role" in ecs.rationale

    # Lightweight Go API under modest traffic -> stays at 256 CPU / 512 MiB
    go_report = _report().model_copy(
        update={
            "services": [
                DetectedService(
                    name="api",
                    service_type=ServiceType.API,
                    language="go",
                    port=8080,
                    has_dockerfile=True,
                    confidence=0.95,
                )
            ]
        }
    )
    go_plan = recommend_architecture(go_report, source_analysis_id=uuid4(), workload_profile=wp)
    go_ecs = next(c for c in go_plan.components if c.type == ComponentType.ECS_SERVICE)
    assert (go_ecs.config["cpu"], go_ecs.config["memory"]) == (256, 512)

    # Oversized single-task capacity raises ValueError instead of silently clamping
    import pytest
    from cloudpilot_ai.architecture.recommender import _snap_to_fargate_tier

    with pytest.raises(ValueError, match="exceeds the maximum supported AWS Fargate task tier"):
        _snap_to_fargate_tier(8192, 65536)
