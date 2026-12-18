"""Tests for Phase 1 architecture quality: caching decisions, sizing, guardrails, and IaC."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest
from cloudpilot_ai.architecture import (
    EditOperation,
    apply_edits_and_merge,
    design_architecture,
    edit_architecture_turn,
    recommend_architecture,
)
from cloudpilot_ai.contracts import (
    AnalysisMeta,
    AnalysisReport,
    ArchitecturePlan,
    CacheLayerSpec,
    CachingDesign,
    Component,
    ComponentType,
    CostEstimate,
    CostLine,
    DataStore,
    DeploymentRecommendation,
    DetectedService,
    RepositoryRef,
    SecurityDesign,
    ServiceType,
    WorkloadProfile,
)
from cloudpilot_ai.deployment import (
    build_deployment_artifact,
    build_terraform_artifact,
)
from cloudpilot_ai.verification.architecture_guardrails import verify_architecture_guardrails
from pydantic import ValidationError

from tests import fixture_repos as repos
from tests.test_analysis_golden import analyze


def _make_report(
    services: list[DetectedService],
    stores: list[str],
    method: str = "container",
) -> AnalysisReport:
    return AnalysisReport(
        repository=RepositoryRef(
            owner="acme", name="cloudshop", branch="main", commit_sha="d" * 40
        ),
        summary="CloudShop application",
        overall_confidence=0.92,
        services=services,
        data_stores=[
            DataStore(
                engine=e,  # type: ignore[arg-type]
                inferred_from="docker-compose.yml",
                confidence=0.95,
            )
            for e in stores
        ],
        recommendation=DeploymentRecommendation(
            method=method,  # type: ignore[arg-type]
            reasoning="Application services detected",
            services=[s.name for s in services],
            automated_by_cloudpilot=True,
            confidence=0.95,
        ),
        meta=AnalysisMeta(
            analyzer_version="2.0.0", files_scanned=20, files_skipped=0, duration_ms=10
        ),
    )


def _api_service(name: str = "api") -> DetectedService:
    return DetectedService(
        name=name,
        service_type=ServiceType.API,
        language="python",
        framework="fastapi",
        port=8000,
        has_dockerfile=True,
        health_endpoint="/health",
        confidence=0.95,
    )


def _web_service(name: str = "web") -> DetectedService:
    return DetectedService(
        name=name,
        service_type=ServiceType.WEB,
        language="typescript",
        framework="nextjs",
        port=3000,
        has_dockerfile=True,
        health_endpoint="/",
        confidence=0.95,
    )


def test_caching_contract_invariants_and_referential_integrity() -> None:
    with pytest.raises(ValidationError, match="requires engine 'redis' or 'memcached'"):
        CacheLayerSpec(
            component_id="cache",
            layer="in_memory_elasticache",
            engine="cloudfront",
            use_cases=["db_query_cache"],
            rationale="Invalid engine for ElastiCache.",
        )

    with pytest.raises(ValidationError, match="requires engine 'cloudfront'"):
        CacheLayerSpec(
            component_id="cdn",
            layer="cdn_cloudfront",
            engine="redis",
            use_cases=["static_assets"],
            rationale="Invalid engine for CloudFront.",
        )

    with pytest.raises(ValidationError, match="multi_az Redis requires num_nodes >= 2"):
        CacheLayerSpec(
            component_id="cache",
            layer="in_memory_elasticache",
            engine="redis",
            num_nodes=1,
            multi_az=True,
            use_cases=["db_query_cache"],
            rationale="Multi-AZ Redis needs primary + replica.",
        )

    with pytest.raises(ValidationError, match="Memcached does not support automatic Multi-AZ"):
        CacheLayerSpec(
            component_id="cache",
            layer="in_memory_elasticache",
            engine="memcached",
            num_nodes=2,
            multi_az=True,
            use_cases=["object_cache"],
            rationale="Memcached has no Multi-AZ failover.",
        )

    with pytest.raises(ValidationError, match="enabled=True requires at least one"):
        CachingDesign(enabled=True, decision_rationale="Enabled without layers.", layers=[])

    layer = CacheLayerSpec(
        component_id="ghost-cache",
        layer="in_memory_elasticache",
        engine="redis",
        use_cases=["db_query_cache"],
        rationale="Cache layer.",
    )
    with pytest.raises(ValidationError, match="enabled=False must not include"):
        CachingDesign(enabled=False, decision_rationale="Disabled with layers.", layers=[layer])

    with pytest.raises(ValidationError, match="unknown component 'ghost-cache'"):
        ArchitecturePlan(
            schema_version="1.2",
            source_analysis_id=uuid4(),
            region="us-east-1",
            components=[Component(id="api", type=ComponentType.ECS_SERVICE, rationale="API")],
            caching=CachingDesign(
                enabled=True,
                decision_rationale="Uses Redis.",
                layers=[layer],
                invalidation_strategy="write_through_or_event_invalidation",
            ),
            security=SecurityDesign(
                network_isolation="private subnets",
                encryption_at_rest=True,
                encryption_in_transit=True,
                secrets_strategy="Secrets Manager",
            ),
            cost=CostEstimate(
                monthly_total=10.0,
                lines=[CostLine(component_id="api", monthly_usd=10.0, basis="1 task")],
                pricing_as_of="2026-10-01",
                confidence=0.8,
            ),
        )


def test_small_and_baseline_plans_omit_unnecessary_cache_with_rationale() -> None:
    report = _make_report(services=[_api_service()], stores=["postgresql"])
    small_wp = WorkloadProfile(expected_users=500, peak_to_avg_ratio=2.0, region="us-east-1")
    small_plan = recommend_architecture(
        report, source_analysis_id=uuid4(), workload_profile=small_wp
    )

    assert small_plan.caching is not None
    assert small_plan.caching.enabled is False
    assert small_plan.caching.layers == []
    assert small_plan.caching.invalidation_strategy == "not_applicable"
    assert "fixed-cost" in small_plan.caching.decision_rationale
    assert all(c.type != ComponentType.ELASTICACHE for c in small_plan.components)

    # container-postgres baseline archetype also includes explicit CachingDesign(enabled=False)
    baseline_report = analyze(repos.FASTAPI_POSTGRES)
    baseline_plan = design_architecture(baseline_report, source_analysis_id=uuid4())
    assert baseline_plan.caching is not None
    assert baseline_plan.caching.enabled is False
    assert "container-postgres" in baseline_plan.caching.decision_rationale


def test_medium_and_spiky_workloads_auto_add_redis_with_pricing_and_iac() -> None:
    report = _make_report(services=[_api_service()], stores=["postgresql"])

    med_wp = WorkloadProfile(expected_users=10_000, peak_to_avg_ratio=2.0, region="us-east-1")
    med_plan = recommend_architecture(report, source_analysis_id=uuid4(), workload_profile=med_wp)
    assert med_plan.caching is not None
    assert med_plan.caching.enabled is True
    assert len(med_plan.caching.layers) == 1
    assert med_plan.caching.layers[0].engine == "redis"
    assert med_plan.caching.layers[0].node_type == "cache.t4g.micro"

    spiky_wp = WorkloadProfile(expected_users=2_000, peak_to_avg_ratio=4.5, region="us-east-1")
    spiky_plan = recommend_architecture(
        report, source_analysis_id=uuid4(), workload_profile=spiky_wp
    )
    assert spiky_plan.caching is not None
    assert spiky_plan.caching.enabled is True
    cache_line = next(
        line for line in spiky_plan.cost.lines if line.component_id.startswith("cache")
    )
    assert cache_line.pricing_source == "price_table"
    assert cache_line.monthly_usd > 0

    tf = build_terraform_artifact(spiky_plan)
    assert tf.validation.valid
    assert 'resource "aws_elasticache_cluster"' in tf.template_yaml

    cfn = build_deployment_artifact(spiky_plan)
    assert cfn.validation.valid
    assert "AWS::ElastiCache::CacheCluster" in cfn.template_yaml
    assert verify_architecture_guardrails(spiky_plan, artifact=cfn).passed


def test_high_traffic_ha_web_plan_gets_multiaz_redis_and_cloudfront_cdn() -> None:
    report = _make_report(services=[_api_service(), _web_service()], stores=["postgresql"])
    wp = WorkloadProfile(
        expected_users=80_000,
        peak_to_avg_ratio=3.0,
        region="us-east-1",
        availability_target=99.99,
    )
    plan = recommend_architecture(report, source_analysis_id=uuid4(), workload_profile=wp)

    assert plan.caching is not None
    assert plan.caching.enabled is True
    by_layer = {layer.layer: layer for layer in plan.caching.layers}
    assert set(by_layer) == {"in_memory_elasticache", "cdn_cloudfront"}

    redis_layer = by_layer["in_memory_elasticache"]
    assert redis_layer.engine == "redis"
    assert redis_layer.node_type == "cache.t4g.small"
    assert redis_layer.num_nodes == 2
    assert redis_layer.multi_az is True
    assert redis_layer.encryption_at_rest is True
    assert redis_layer.encryption_in_transit is True

    cdn_layer = by_layer["cdn_cloudfront"]
    assert cdn_layer.engine == "cloudfront"

    # Two cache.t4g.small nodes (2x nodes * 2x small multiplier = 4x micro rate)
    micro_only_plan = recommend_architecture(
        _make_report(services=[_api_service()], stores=["postgresql", "redis"]),
        source_analysis_id=uuid4(),
        workload_profile=WorkloadProfile(expected_users=1_500, region="us-east-1"),
    )
    micro_cost = next(
        line.monthly_usd
        for line in micro_only_plan.cost.lines
        if line.component_id.startswith("cache")
    )
    small_multiaz_cost = next(
        line.monthly_usd for line in plan.cost.lines if line.component_id.startswith("cache")
    )
    assert small_multiaz_cost == pytest.approx(micro_cost * 4, abs=0.02)

    tf = build_terraform_artifact(plan)
    assert tf.validation.valid
    assert 'resource "aws_elasticache_replication_group"' in tf.template_yaml
    assert "at_rest_encryption_enabled = true" in tf.template_yaml
    assert "transit_encryption_enabled = true" in tf.template_yaml
    assert 'resource "aws_cloudfront_distribution"' in tf.template_yaml
    assert 'origin_id   = "alb-origin"' in tf.template_yaml

    cfn = build_deployment_artifact(plan)
    assert cfn.validation.valid
    assert "AWS::ElastiCache::ReplicationGroup" in cfn.template_yaml
    assert "AtRestEncryptionEnabled: true" in cfn.template_yaml
    assert "AWS::CloudFront::Distribution" in cfn.template_yaml
    assert "AlbOrigin" in cfn.template_yaml
    assert verify_architecture_guardrails(plan, artifact=cfn).passed


def test_memcached_detection_and_static_site_caching() -> None:
    mem_report = _make_report(services=[_api_service()], stores=["postgresql", "memcached"])
    mem_wp = WorkloadProfile(expected_users=60_000, region="us-east-1", availability_target=99.99)
    mem_plan = recommend_architecture(
        mem_report, source_analysis_id=uuid4(), workload_profile=mem_wp
    )

    assert mem_plan.caching is not None
    assert mem_plan.caching.enabled is True
    mem_layer = mem_plan.caching.layers[0]
    assert mem_layer.engine == "memcached"
    assert mem_layer.multi_az is False
    assert mem_layer.num_nodes == 2

    tf = build_terraform_artifact(mem_plan)
    assert tf.validation.valid
    assert 'engine          = "memcached"' in tf.template_yaml
    assert "from_port       = 11211" in tf.template_yaml

    cfn = build_deployment_artifact(mem_plan)
    assert cfn.validation.valid
    assert "Engine: memcached" in cfn.template_yaml
    assert "FromPort: 11211" in cfn.template_yaml
    assert verify_architecture_guardrails(mem_plan, artifact=cfn).passed

    # Static site uses CloudFront CDN caching
    static_report = _make_report(services=[], stores=[], method="static_site")
    static_plan = recommend_architecture(static_report, source_analysis_id=uuid4())
    assert static_plan.caching is not None
    assert static_plan.caching.enabled is True
    assert static_plan.caching.layers[0].layer == "cdn_cloudfront"
    assert static_plan.caching.invalidation_strategy == "versioned_assets_and_path_invalidation"


def test_editor_syncs_and_prunes_caching_design_and_parses_memcached() -> None:
    report = _make_report(services=[_api_service()], stores=["postgresql"])
    wp = WorkloadProfile(expected_users=10_000, region="us-east-1")
    plan = recommend_architecture(report, source_analysis_id=uuid4(), workload_profile=wp)
    cache_id = next(c.id for c in plan.components if c.type == ComponentType.ELASTICACHE)

    removed, _, conflicts, _ = apply_edits_and_merge(
        plan,
        chat_ops=[EditOperation(op="remove_component", component_id=cache_id, source="chat")],
    )
    assert not conflicts
    assert removed.caching is not None
    assert removed.caching.enabled is False
    assert removed.caching.layers == []
    assert verify_architecture_guardrails(removed).passed

    turn = edit_architecture_turn(removed, chat_message="add memcached")
    assert turn.plan.caching is not None
    assert turn.plan.caching.enabled is True
    assert len(turn.plan.caching.layers) == 1
    assert turn.plan.caching.layers[0].engine == "memcached"
    assert turn.template_validation.valid
    assert verify_architecture_guardrails(turn.plan).passed


def test_guardrails_reject_unsafe_or_inconsistent_cache_configurations() -> None:
    report = _make_report(services=[_api_service()], stores=["postgresql", "redis"])
    plan = recommend_architecture(report, source_analysis_id=uuid4())

    # 1. Disabled at-rest encryption
    unencrypted = [
        c.model_copy(update={"config": {**c.config, "at_rest_encryption": False}})
        if c.type == ComponentType.ELASTICACHE
        else c
        for c in plan.components
    ]
    rep1 = verify_architecture_guardrails(plan.model_copy(update={"components": unencrypted}))
    assert not rep1.passed
    assert any("at_rest_encryption" in v for v in rep1.violations)

    # 2. Invalid cache engine
    bad_engine = [
        c.model_copy(update={"config": {**c.config, "engine": "varnish"}})
        if c.type == ComponentType.ELASTICACHE
        else c
        for c in plan.components
    ]
    rep2 = verify_architecture_guardrails(plan.model_copy(update={"components": bad_engine}))
    assert not rep2.passed
    assert any("unsupported engine" in v for v in rep2.violations)

    # 3. Multi-AZ enabled with only 1 node
    bad_nodes = [
        c.model_copy(update={"config": {**c.config, "multi_az": True, "num_cache_nodes": 1}})
        if c.type == ComponentType.ELASTICACHE
        else c
        for c in plan.components
    ]
    rep3 = verify_architecture_guardrails(plan.model_copy(update={"components": bad_nodes}))
    assert not rep3.passed
    assert any("num_cache_nodes=1" in v for v in rep3.violations)


def test_contracts_stay_byte_identical_after_caching_changes() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    src = (repo_root / "ai" / "src" / "cloudpilot_ai" / "contracts.py").read_text(encoding="utf-8")
    ctx = (repo_root / "project_context" / "contracts" / "ai_contracts.py").read_text(
        encoding="utf-8"
    )
    assert src == ctx
