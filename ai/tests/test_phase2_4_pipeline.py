"""Tests for Phase 2 (Architecture), Phase 3 (Chat + Canvas Editing), and Phase 4 (CFN/SAM)."""

from __future__ import annotations

from uuid import uuid4

from cloudpilot_ai.architecture import (
    CanvasEvent,
    EditOperation,
    apply_edits_and_merge,
    edit_architecture_turn,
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


def test_phase2_recommend_architecture_variants() -> None:
    aid = uuid4()
    # 1. Container + Postgres + Redis (general recommender)
    plan = recommend_architecture(
        _sample_report(stores=["postgresql", "redis"]),
        source_analysis_id=aid,
    )
    types = {c.type for c in plan.components}
    assert ComponentType.ECS_SERVICE in types
    assert ComponentType.RDS in types
    assert ComponentType.ELASTICACHE in types
    assert plan.cost.monthly_total > 0

    # 2. Static site
    static_plan = recommend_architecture(
        _sample_report(method="static_site", stores=[]), source_analysis_id=aid
    )
    assert {c.type for c in static_plan.components} == {ComponentType.S3, ComponentType.CLOUDFRONT}

    # 3. Serverless
    sls_plan = recommend_architecture(
        _sample_report(method="serverless", stores=[]), source_analysis_id=aid
    )
    assert ComponentType.LAMBDA in {c.type for c in sls_plan.components}


def test_phase3_chat_and_canvas_merge_with_cycle_and_cost_recompute() -> None:
    plan = recommend_architecture(_sample_report(stores=["postgresql"]), source_analysis_id=uuid4())
    initial_cost = plan.cost.monthly_total

    # 1 chat edit + 1 drag-and-drop event in one turn
    canvas_add = CanvasEvent(
        event_type="resource_added",
        resource_id="cache-redis",
        resource_type=ComponentType.ELASTICACHE,
        config={"engine": "redis", "node_type": "cache.t4g.micro"},
        timestamp_seq=2,
    )
    res = edit_architecture_turn(
        plan,
        chat_message="switch the DB to Aurora",
        canvas_events=[canvas_add],
    )
    assert res.template_validation.valid
    assert any(c.id == "cache-redis" for c in res.plan.components)
    db_comp = next(c for c in res.plan.components if c.type == ComponentType.RDS)
    assert db_comp.config["engine"] == "aurora-postgresql"
    assert res.plan.cost.monthly_total > initial_cost
    assert "AWS::RDS::DBCluster" in res.template_yaml
    assert "AWS::ElastiCache::CacheCluster" in res.template_yaml

    # Cycle rejection test
    cycle_op = EditOperation(op="connect", component_id="vpc", target_id="alb", source="chat")
    _, _, conflicts, _ = apply_edits_and_merge(res.plan, chat_ops=[cycle_op])
    assert any("cycle" in c.lower() for c in conflicts)


def test_phase4_cfn_and_sam_generation_and_validation() -> None:
    plan = recommend_architecture(
        _sample_report(method="serverless", stores=[]), source_analysis_id=uuid4()
    )
    artifact = build_deployment_artifact(plan, stack_name="acme-sls", use_sam=True)
    assert artifact.format == "sam"
    assert artifact.validation.valid
    assert "Transform: AWS::Serverless-2016-10-31" in artifact.template_yaml
    assert "AWS::Serverless::Function" in artifact.template_yaml
    assert any("sam deploy" in cmd for cmd in artifact.deploy_commands)

    bad = validate_cfn_template("Resources:\n  BadRes:\n    Type: NotAWS::Foo\n")
    assert not bad.valid
    assert any(i.code in {"MISSING_FORMAT_VERSION", "INVALID_RESOURCE_TYPE"} for i in bad.issues)

    # Ensure CFN YAML generation works for full container stack
    cplan = recommend_architecture(
        _sample_report(stores=["postgresql"]), source_analysis_id=uuid4()
    )
    yaml_text = generate_cfn_template(cplan, use_sam=False)
    assert validate_cfn_template(yaml_text).valid
