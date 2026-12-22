"""Tests for Phase 2 (Architecture), Phase 3 (Chat + Canvas Editing), and Phase 4 (CFN/SAM)."""

from __future__ import annotations

import shutil
from uuid import uuid4

import pytest
from cloudpilot_ai.architecture import (
    CanvasEvent,
    EditOperation,
    apply_edits_and_merge,
    edit_architecture_turn,
    parse_chat_edits,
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
from cloudpilot_ai.deployment import (
    build_deployment_artifact,
    generate_cfn_template,
    validate_cfn_template,
)


def _sample_report(
    *,
    method: str = "container",
    stores: list[str] | None = None,
) -> AnalysisReport:
    sha = "a" * 40
    ds_list = [
        DataStore(engine=e, inferred_from="compose.yaml", confidence=0.95)  # type: ignore[arg-type]
        for e in (stores if stores is not None else ["postgresql"])
    ]
    return AnalysisReport(
        repository=RepositoryRef(owner="acme", name="shop-api", branch="main", commit_sha=sha),
        summary="FastAPI service with PostgreSQL",
        overall_confidence=0.9,
        services=[
            DetectedService(
                name="api",
                service_type=ServiceType.API,
                language="python",
                framework="fastapi",
                port=8000,
                has_dockerfile=True,
                health_endpoint="/health",
                confidence=0.95,
            )
        ],
        data_stores=ds_list,
        recommendation=DeploymentRecommendation(
            method=method,  # type: ignore[arg-type]
            reasoning="Detected Dockerfile and HTTP API",
            services=["api"],
            automated_by_cloudpilot=True,
            confidence=0.95,
        ),
        meta=AnalysisMeta(
            analyzer_version="2.0.0", files_scanned=20, files_skipped=0, duration_ms=15
        ),
    )


def test_phase2_aurora_and_elasticache_resolve_from_price_table() -> None:
    plan = recommend_architecture(
        _sample_report(stores=["postgresql", "redis"]),
        source_analysis_id=uuid4(),
    )
    res = edit_architecture_turn(plan, chat_message="switch the DB to Aurora")
    by_id = {line.component_id: line for line in res.plan.cost.lines}

    db_line = next(line for cid, line in by_id.items() if cid.startswith("db"))
    cache_line = next(line for cid, line in by_id.items() if cid.startswith("cache"))
    vpc_line = by_id["vpc"]

    assert db_line.pricing_source == "price_table"
    assert "Aurora Serverless v2" in db_line.basis
    assert cache_line.pricing_source == "price_table"
    assert vpc_line.pricing_source == "fallback_baseline"


def test_phase3_chat_intents_cover_all_six_ops_and_clarification() -> None:
    plan = recommend_architecture(
        _sample_report(stores=["postgresql", "redis"]),
        source_analysis_id=uuid4(),
    )
    ecs_id = next(c.id for c in plan.components if c.type == ComponentType.ECS_SERVICE)
    cache_id = next(c.id for c in plan.components if c.type == ComponentType.ELASTICACHE)

    assert parse_chat_edits("add ec2", plan).operations[0].op == "add_component"
    assert parse_chat_edits(f"remove {cache_id}", plan).operations[0].op == "remove_component"
    assert parse_chat_edits("scale ecs to 3", plan).operations[0].op == "update_config"
    assert parse_chat_edits(f"connect {cache_id} to {ecs_id}", plan).operations[0].op == "connect"
    assert (
        parse_chat_edits(f"disconnect {ecs_id} from {cache_id}", plan).operations[0].op
        == "disconnect"
    )
    assert (
        parse_chat_edits(f"replace {ecs_id} with lambda", plan).operations[0].op == "replace_type"
    )

    ambig = parse_chat_edits("make it better somehow", plan)
    assert ambig.requires_clarification
    assert ambig.clarification_question


def test_phase3_merge_edge_cases_and_conflict_explanations() -> None:
    plan = recommend_architecture(
        _sample_report(stores=["postgresql", "redis"]),
        source_analysis_id=uuid4(),
    )
    cache_id = next(c.id for c in plan.components if c.type == ComponentType.ELASTICACHE)
    ecs_id = next(c.id for c in plan.components if c.type == ComponentType.ECS_SERVICE)

    # 1. Concurrent chat update_config vs canvas resource_removed on same timestamp_seq
    chat_upd = EditOperation(
        op="update_config",
        component_id=cache_id,
        config_patch={"node_type": "cache.t4g.small"},
        source="chat",
        timestamp_seq=1,
    )
    canvas_rem = CanvasEvent(
        event_type="resource_removed",
        resource_id=cache_id,
        timestamp_seq=1,
    )
    merged, _, conflicts, diff = apply_edits_and_merge(
        plan, chat_ops=[chat_upd], canvas_events=[canvas_rem]
    )
    assert all(c.id != cache_id for c in merged.components)
    assert any("superseded" in c for c in conflicts)
    assert any(f"Removed {cache_id}" in d for d in diff)

    # 2. Cycle rejection after prior remove_component
    cycle_op = EditOperation(op="connect", component_id="vpc", target_id=ecs_id, source="chat")
    _, _, cycle_conflicts, _ = apply_edits_and_merge(merged, chat_ops=[cycle_op])
    assert any("cycle" in c.lower() for c in cycle_conflicts)

    # 3. replace_type preserves valid DAG edges
    rep_op = EditOperation(
        op="replace_type",
        component_id=ecs_id,
        component_type=ComponentType.LAMBDA,
        source="chat",
    )
    rep_plan, _, rep_conflicts, _ = apply_edits_and_merge(merged, chat_ops=[rep_op])
    assert not rep_conflicts
    assert next(c for c in rep_plan.components if c.id == ecs_id).type == ComponentType.LAMBDA


def test_phase4_managed_vs_external_network_and_multi_archetype_cfn() -> None:
    # Container managed network. Automated plans ship as the real OpenTofu stack instead, so the
    # template generator is exercised with a workload profile (the generic path).
    cplan = recommend_architecture(
        _sample_report(stores=["postgresql"]),
        source_analysis_id=uuid4(),
        workload_profile=WorkloadProfile(expected_users=5000),
    )
    managed_yaml = generate_cfn_template(cplan, network_mode="managed")
    assert "PublicSubnetA" in managed_yaml
    assert "PrivateSubnetB" in managed_yaml
    assert "AlbSecurityGroup" in managed_yaml
    assert "ServiceSecurityGroup" in managed_yaml
    assert "AlbTargetGroup" in managed_yaml
    assert "LoadBalancers:" in managed_yaml

    # Container external network
    ext_artifact = build_deployment_artifact(cplan, network_mode="external")
    assert "ExistingVpcId" in ext_artifact.template_yaml
    assert "ExistingSubnetIds" in ext_artifact.template_yaml
    assert "PublicSubnetA" not in ext_artifact.template_yaml
    assert ext_artifact.validation.valid

    # Static site (S3 + CloudFront + OAC)
    splan = recommend_architecture(
        _sample_report(method="static_site", stores=[]), source_analysis_id=uuid4()
    )
    syaml = generate_cfn_template(splan)
    assert "AWS::S3::Bucket" in syaml
    assert "AWS::CloudFront::OriginAccessControl" in syaml
    assert validate_cfn_template(syaml).valid

    # Serverless (Lambda + DynamoDB + IAM Role)
    sls_plan = recommend_architecture(
        _sample_report(method="serverless", stores=["dynamodb"]), source_analysis_id=uuid4()
    )
    sls_yaml = generate_cfn_template(sls_plan, use_sam=False)
    assert "AWS::Lambda::Function" in sls_yaml
    assert "AWS::DynamoDB::Table" in sls_yaml
    assert "AWS::IAM::Role" in sls_yaml
    assert validate_cfn_template(sls_yaml).valid


def test_phase4_builtin_validator_fallback_when_cfn_lint_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PATH", "")
    cplan = recommend_architecture(
        _sample_report(stores=["postgresql"]), source_analysis_id=uuid4()
    )
    good = validate_cfn_template(generate_cfn_template(cplan))
    assert good.valid
    assert good.validator == "builtin"
    assert not good.cfn_lint_ran

    bad = validate_cfn_template("Resources:\n  BadRes:\n    Type: NotAWS::Foo\n")
    assert not bad.valid
    assert bad.validator == "builtin"


@pytest.mark.skipif(shutil.which("cfn-lint") is None, reason="cfn-lint binary not installed")
def test_phase4_cfn_lint_clean_on_a_container_plan() -> None:
    cplan = recommend_architecture(
        _sample_report(stores=["postgresql"]),
        source_analysis_id=uuid4(),
        workload_profile=WorkloadProfile(expected_users=5000),
    )
    res = validate_cfn_template(generate_cfn_template(cplan, network_mode="managed"))
    assert res.cfn_lint_ran
    assert res.validator == "cfn-lint"
    assert res.valid, f"cfn-lint errors: {res.issues}"
