"""Tests for architecture quality: caching decisions, storage/memory sizing, guardrails, IaC."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest
import yaml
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
    Dependency,
    DeploymentManagerDesign,
    DeploymentRecommendation,
    DetectedService,
    MemorySizingSpec,
    ReleaseVersioningSpec,
    RepositoryRef,
    RolloutAlarmSpec,
    SecurityDesign,
    ServiceType,
    StorageMemoryDesign,
    StorageVolumeSpec,
    WorkloadProfile,
)
from cloudpilot_ai.deployment import (
    build_ansible_artifact,
    build_deployment_artifact,
    build_terraform_artifact,
)
from cloudpilot_ai.deployment.cicd_generator import (
    build_cicd_artifact,
    validate_cicd_artifact,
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


def test_storage_memory_contract_invariants_and_referential_integrity() -> None:
    with pytest.raises(ValidationError, match="must have durability='ephemeral'"):
        StorageVolumeSpec(
            component_id="api",
            storage_kind="fargate_ephemeral",
            mount_or_purpose="container scratch layer",
            size_gb=21,
            durability="persistent",
            rationale="Invalid durability.",
        )

    with pytest.raises(ValidationError, match="between 21 and 200 GiB"):
        StorageVolumeSpec(
            component_id="api",
            storage_kind="fargate_ephemeral",
            mount_or_purpose="container scratch layer",
            size_gb=10,
            durability="ephemeral",
            rationale="Too small.",
        )

    with pytest.raises(ValidationError, match="must set shared_across_instances=True"):
        StorageVolumeSpec(
            component_id="efs",
            storage_kind="efs_shared",
            mount_or_purpose="/mnt/efs",
            size_gb=20,
            shared_across_instances=False,
            rationale="EFS is shared.",
        )

    with pytest.raises(ValidationError, match="cannot set shared_across_instances=True"):
        StorageVolumeSpec(
            component_id="ec2",
            storage_kind="ebs_gp3",
            mount_or_purpose="/",
            size_gb=20,
            shared_across_instances=True,
            rationale="EBS is single-host.",
        )

    with pytest.raises(ValidationError, match="between 128 and 10240 MiB"):
        MemorySizingSpec(
            component_id="fn",
            compute_kind="lambda",
            allocated_memory_mib=16384,
            cpu_units_or_vcpu="proportional",
            oom_headroom_note="Too big for Lambda.",
            swap_policy="disabled_serverless",
            rationale="Exceeds Lambda max.",
        )

    bad_vol = StorageVolumeSpec(
        component_id="ghost-disk",
        storage_kind="ebs_gp3",
        mount_or_purpose="/",
        size_gb=20,
        rationale="Unknown target.",
    )
    with pytest.raises(ValidationError, match="unknown component 'ghost-disk'"):
        ArchitecturePlan(
            schema_version="1.2",
            source_analysis_id=uuid4(),
            region="us-east-1",
            components=[Component(id="api", type=ComponentType.ECS_SERVICE, rationale="API")],
            storage_and_memory=StorageMemoryDesign(
                volumes=[bad_vol],
                memory_profiles=[],
                local_disk_write_policy="Ephemeral.",
                summary="Test",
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


def test_sqlite_triggers_local_disk_warnings_and_upload_libs_add_s3() -> None:
    sqlite_report = _make_report(services=[_api_service()], stores=["sqlite"])
    plan = recommend_architecture(sqlite_report, source_analysis_id=uuid4())

    assert any(r.code == "LOCAL_DISK_SQLITE" for r in plan.risks)
    assert plan.storage_and_memory is not None
    assert any("SQLite detected" in w for w in plan.storage_and_memory.local_disk_warnings)
    assert "ephemeral" in plan.storage_and_memory.local_disk_write_policy.lower()

    upload_report = _make_report(services=[_api_service()], stores=["postgresql"]).model_copy(
        update={
            "dependencies": [
                Dependency(name="boto3", ecosystem="pypi", manifest_path="requirements.txt"),
                Dependency(name="pillow", ecosystem="pypi", manifest_path="requirements.txt"),
            ]
        }
    )
    upload_plan = recommend_architecture(
        upload_report,
        source_analysis_id=uuid4(),
        workload_profile=WorkloadProfile(expected_users=5_000, region="us-east-1"),
    )
    s3_comps = [c for c in upload_plan.components if c.type == ComponentType.S3]
    assert len(s3_comps) == 1
    assert s3_comps[0].id.startswith("uploads-bucket")
    s3_line = next(line for line in upload_plan.cost.lines if line.component_id == s3_comps[0].id)
    assert s3_line.pricing_source == "price_table"
    assert upload_plan.storage_and_memory is not None
    assert any(v.storage_kind == "s3_object" for v in upload_plan.storage_and_memory.volumes)


def test_shared_filesystem_signal_adds_efs_and_emits_valid_tf_and_cfn() -> None:
    report = _make_report(services=[_api_service()], stores=["postgresql"]).model_copy(
        update={
            "dependencies": [
                Dependency(name="wordpress", ecosystem="other", manifest_path="composer.json")
            ]
        }
    )
    plan = recommend_architecture(
        report,
        source_analysis_id=uuid4(),
        workload_profile=WorkloadProfile(expected_users=5_000, region="us-east-1"),
    )

    efs = next(c for c in plan.components if c.type == ComponentType.EFS)
    assert efs.config["encrypted"] is True
    efs_line = next(line for line in plan.cost.lines if line.component_id == efs.id)
    assert efs_line.monthly_usd > 0
    assert plan.storage_and_memory is not None
    assert any(v.storage_kind == "efs_shared" for v in plan.storage_and_memory.volumes)

    tf = build_terraform_artifact(plan)
    assert tf.validation.valid
    assert 'resource "aws_efs_file_system"' in tf.template_yaml
    assert 'resource "aws_efs_mount_target"' in tf.template_yaml
    assert "from_port       = 2049" in tf.template_yaml

    cfn = build_deployment_artifact(plan)
    assert cfn.validation.valid
    assert "AWS::EFS::FileSystem" in cfn.template_yaml
    assert "AWS::EFS::MountTarget" in cfn.template_yaml
    assert verify_architecture_guardrails(plan, artifact=cfn).passed


def test_ml_memory_and_disk_sizing_across_fargate_ec2_and_lambda() -> None:
    ml_deps = [
        Dependency(name="torch", ecosystem="pypi", manifest_path="requirements.txt"),
        Dependency(name="transformers", ecosystem="pypi", manifest_path="requirements.txt"),
    ]
    ml_report = _make_report(services=[_api_service()], stores=["postgresql"]).model_copy(
        update={"dependencies": ml_deps}
    )

    # 1. Fargate ML: elevated ephemeral storage (50 GiB) + larger RAM profile
    ecs_plan = recommend_architecture(
        ml_report,
        source_analysis_id=uuid4(),
        workload_profile=WorkloadProfile(expected_users=5_000, region="us-east-1"),
    )
    ecs = next(c for c in ecs_plan.components if c.type == ComponentType.ECS_SERVICE)
    assert ecs.config["ephemeral_storage_gb"] == 50
    ecs_mem = ecs.config["memory"]
    assert isinstance(ecs_mem, int)
    assert ecs_mem >= 2048
    tf_ecs = build_terraform_artifact(ecs_plan)
    assert "size_in_gib = 50" in tf_ecs.template_yaml
    assert 'storage_type      = "gp3"' in tf_ecs.template_yaml
    cfn_ecs = build_deployment_artifact(ecs_plan)
    assert cfn_ecs.validation.valid
    assert "SizeInGiB: 50" in cfn_ecs.template_yaml
    assert "StorageType: gp3" in cfn_ecs.template_yaml

    # 2. EC2 single_server_nginx ML: t4g.large (8192 MiB), 50 GB gp3 EBS, Ansible memory/log limits
    ec2_plan = recommend_architecture(
        ml_report,
        source_analysis_id=uuid4(),
        hosting_mode="single_server_nginx",
    )
    ec2 = next(c for c in ec2_plan.components if c.type == ComponentType.EC2)
    assert ec2.config["instance_type"] == "t4g.large"
    assert ec2.config["memory_mib"] == 8192
    assert ec2.config["root_volume_size_gb"] == 50
    assert ec2.config["root_volume_encrypted"] is True
    assert ec2_plan.storage_and_memory is not None
    assert any(v.storage_kind == "ebs_gp3" for v in ec2_plan.storage_and_memory.volumes)
    assert any(m.allocated_memory_mib == 8192 for m in ec2_plan.storage_and_memory.memory_profiles)

    ans = build_ansible_artifact(ec2_plan)
    assert ans.validation.valid
    playbook = yaml.safe_load(ans.template_yaml)
    systemd_content = next(
        task["ansible.builtin.copy"]["content"]
        for task in playbook[0]["tasks"]
        if "ansible.builtin.copy" in task and "systemd" in task["ansible.builtin.copy"]["dest"]
    )
    assert "--memory 6144m" in systemd_content
    assert "--log-opt max-size=20m --log-opt max-file=5" in systemd_content

    tf_ec2 = build_terraform_artifact(ec2_plan)
    assert tf_ec2.validation.valid
    assert "root_block_device" in tf_ec2.template_yaml
    assert "volume_size = 50" in tf_ec2.template_yaml
    assert "encrypted   = true" in tf_ec2.template_yaml

    cfn_ec2 = build_deployment_artifact(ec2_plan)
    assert cfn_ec2.validation.valid
    assert "BlockDeviceMappings:" in cfn_ec2.template_yaml
    assert "VolumeSize: 50" in cfn_ec2.template_yaml

    # 3. Lambda ML: 2048 MiB
    sls_plan = recommend_architecture(
        ml_report,
        source_analysis_id=uuid4(),
        workload_profile=WorkloadProfile(expected_users=200, region="us-east-1"),
    )
    fn = next(c for c in sls_plan.components if c.type == ComponentType.LAMBDA)
    assert fn.config["memory_mb"] == 2048


def test_editor_adds_efs_and_prunes_storage_and_memory_on_remove() -> None:
    report = _make_report(services=[_api_service()], stores=["postgresql"])
    plan = recommend_architecture(
        report,
        source_analysis_id=uuid4(),
        workload_profile=WorkloadProfile(expected_users=5_000, region="us-east-1"),
    )
    turn = edit_architecture_turn(plan, chat_message="add efs")
    assert turn.plan.storage_and_memory is not None
    assert any(v.storage_kind == "efs_shared" for v in turn.plan.storage_and_memory.volumes)
    assert turn.template_validation.valid
    assert verify_architecture_guardrails(turn.plan).passed

    efs_id = next(c.id for c in turn.plan.components if c.type == ComponentType.EFS)
    removed, _, conflicts, _ = apply_edits_and_merge(
        turn.plan,
        chat_ops=[EditOperation(op="remove_component", component_id=efs_id, source="chat")],
    )
    assert not conflicts
    assert removed.storage_and_memory is not None
    assert all(v.component_id != efs_id for v in removed.storage_and_memory.volumes)
    assert verify_architecture_guardrails(removed).passed


def test_guardrails_reject_invalid_memory_tiers_ephemeral_bounds_and_unencrypted_disks() -> None:
    report = _make_report(services=[_api_service()], stores=["postgresql"])
    plan = recommend_architecture(
        report,
        source_analysis_id=uuid4(),
        workload_profile=WorkloadProfile(expected_users=5_000, region="us-east-1"),
    )

    # 1. Invalid Fargate CPU/memory combination
    bad_fargate = [
        c.model_copy(update={"config": {**c.config, "cpu": 256, "memory": 8192}})
        if c.type == ComponentType.ECS_SERVICE
        else c
        for c in plan.components
    ]
    g1 = verify_architecture_guardrails(plan.model_copy(update={"components": bad_fargate}))
    assert not g1.passed
    assert any("invalid CPU/memory combination" in v for v in g1.violations)

    # 2. Ephemeral storage out of Fargate bounds
    bad_eph = [
        c.model_copy(update={"config": {**c.config, "ephemeral_storage_gb": 10}})
        if c.type == ComponentType.ECS_SERVICE
        else c
        for c in plan.components
    ]
    g2 = verify_architecture_guardrails(plan.model_copy(update={"components": bad_eph}))
    assert not g2.passed
    assert any("ephemeral_storage_gb=10" in v for v in g2.violations)

    # 3. Unencrypted RDS storage
    bad_rds = [
        c.model_copy(update={"config": {**c.config, "storage_encrypted": False}})
        if c.type == ComponentType.RDS
        else c
        for c in plan.components
    ]
    g3 = verify_architecture_guardrails(plan.model_copy(update={"components": bad_rds}))
    assert not g3.passed
    assert any("storage_encrypted" in v for v in g3.violations)

    # 4. Baseline container_postgres plan also has storage_and_memory and passes guardrails
    baseline = design_architecture(analyze(repos.FASTAPI_POSTGRES), source_analysis_id=uuid4())
    assert baseline.storage_and_memory is not None
    assert verify_architecture_guardrails(baseline).passed


def test_deployment_manager_contract_invariants_and_referential_integrity() -> None:
    with pytest.raises(ValidationError, match="forbid_mutable_latest_tag=True"):
        ReleaseVersioningSpec(
            artifact_tagging="git_sha_and_digest",
            forbid_mutable_latest_tag=False,
            versioned_runtime_unit="ecs_task_definition_revision",
            immutable_artifact_store="ecr_immutable_tags",
            rollback_target_note="Must forbid :latest.",
        )

    with pytest.raises(ValidationError, match="greater than or equal to 2"):
        ReleaseVersioningSpec(
            artifact_tagging="git_sha_and_digest",
            versioned_runtime_unit="ecs_task_definition_revision",
            retained_previous_versions=1,
            immutable_artifact_store="ecr_immutable_tags",
            rollback_target_note="Needs at least 2 versions.",
        )

    valid_ver = ReleaseVersioningSpec(
        artifact_tagging="git_sha_and_digest",
        versioned_runtime_unit="ecs_task_definition_revision",
        immutable_artifact_store="ecr_immutable_tags",
        rollback_target_note="Keep 5 versions.",
    )
    info_alarm = RolloutAlarmSpec(
        alarm_name="cp-api-latency",
        component_id="api",
        namespace="AWS/ApplicationELB",
        metric_name="TargetResponseTime",
        threshold=2.0,
        triggers_rollback=False,
        rationale="Watch latency only.",
    )
    with pytest.raises(ValidationError, match="triggers_rollback=True"):
        DeploymentManagerDesign(
            controller="ecs_deployment_controller",
            concurrency_lock="ecs_single_active_deployment",
            versioning=valid_ver,
            rollout_alarms=[info_alarm],
            alarm_rollback_enabled=True,
            post_deploy_verification=["Check health"],
            summary="Missing rollback alarm.",
        )

    ghost_alarm = info_alarm.model_copy(
        update={"component_id": "ghost-alb", "triggers_rollback": True}
    )
    with pytest.raises(ValidationError, match="unknown component 'ghost-alb'"):
        ArchitecturePlan(
            schema_version="1.2",
            source_analysis_id=uuid4(),
            region="us-east-1",
            components=[Component(id="api", type=ComponentType.ECS_SERVICE, rationale="API")],
            deployment_manager=DeploymentManagerDesign(
                controller="ecs_deployment_controller",
                concurrency_lock="ecs_single_active_deployment",
                versioning=valid_ver,
                rollout_alarms=[ghost_alarm],
                post_deploy_verification=["Check health"],
                summary="Test",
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


def test_deployment_manager_rolling_vs_blue_green_with_alarms_and_immutable_ecr() -> None:
    report = _make_report(services=[_api_service()], stores=["postgresql"])

    # 1. Standard SLA (99.9%) -> ECS deployment controller + single active deployment lock
    rolling_plan = recommend_architecture(
        report,
        source_analysis_id=uuid4(),
        workload_profile=WorkloadProfile(
            expected_users=5_000, region="us-east-1", availability_target=99.9
        ),
    )
    ecr = next(c for c in rolling_plan.components if c.type == ComponentType.ECR)
    assert ecr.config["image_tag_mutability"] == "IMMUTABLE"
    assert rolling_plan.deployment_manager is not None
    assert rolling_plan.deployment_manager.controller == "ecs_deployment_controller"
    assert rolling_plan.deployment_manager.concurrency_lock == "ecs_single_active_deployment"
    assert rolling_plan.deployment_manager.versioning.forbid_mutable_latest_tag is True
    assert rolling_plan.deployment_manager.versioning.retained_previous_versions >= 5

    tf_roll = build_terraform_artifact(rolling_plan)
    assert tf_roll.validation.valid
    assert 'image_tag_mutability = "IMMUTABLE"' in tf_roll.template_yaml
    assert 'resource "aws_cloudwatch_metric_alarm"' in tf_roll.template_yaml
    assert "alarm_names =" in tf_roll.template_yaml

    cfn_roll = build_deployment_artifact(rolling_plan)
    assert cfn_roll.validation.valid
    assert "ImageTagMutability: IMMUTABLE" in cfn_roll.template_yaml
    assert "AWS::CloudWatch::Alarm" in cfn_roll.template_yaml
    assert "AlarmNames:" in cfn_roll.template_yaml
    assert verify_architecture_guardrails(rolling_plan, artifact=cfn_roll).passed

    # 2. High SLA (99.99%) -> CodeDeploy Blue/Green + deployment group lock + 300s bake time
    bg_plan = recommend_architecture(
        report,
        source_analysis_id=uuid4(),
        workload_profile=WorkloadProfile(
            expected_users=5_000, region="us-east-1", availability_target=99.99
        ),
    )
    assert bg_plan.deployment_manager is not None
    assert bg_plan.deployment_manager.controller == "aws_codedeploy_blue_green"
    assert bg_plan.deployment_manager.concurrency_lock == "codedeploy_deployment_group_lock"
    assert bg_plan.deployment_manager.bake_time_sec == 300
    assert verify_architecture_guardrails(bg_plan).passed


def test_deployment_manager_across_serverless_nginx_static_and_baseline_and_cicd() -> None:
    # 1. Serverless
    sls_plan = recommend_architecture(
        _make_report(services=[_api_service()], stores=["postgresql"]),
        source_analysis_id=uuid4(),
        workload_profile=WorkloadProfile(expected_users=200, region="us-east-1"),
    )
    assert sls_plan.deployment_manager is not None
    assert sls_plan.deployment_manager.controller == "aws_codedeploy_lambda_canary"
    assert sls_plan.deployment_manager.versioning.artifact_tagging == "lambda_immutable_version"
    assert verify_architecture_guardrails(sls_plan).passed

    # 2. Single-server Nginx + versioned Ansible release SHA
    ec2_plan = recommend_architecture(
        _make_report(services=[_api_service()], stores=["postgresql"]),
        source_analysis_id=uuid4(),
        hosting_mode="single_server_nginx",
    )
    assert ec2_plan.deployment_manager is not None
    assert ec2_plan.deployment_manager.controller == "systemd_nginx_release_manager"
    assert ec2_plan.deployment_manager.concurrency_lock == "host_flock_release_lock"
    ans = build_ansible_artifact(ec2_plan)
    assert ans.validation.valid
    assert "app_release_sha" in ans.template_yaml
    assert ":latest" not in ans.template_yaml
    assert verify_architecture_guardrails(ec2_plan, artifact=ans).passed

    # 3. Static site
    static_plan = recommend_architecture(
        _make_report(services=[], stores=[], method="static_site"),
        source_analysis_id=uuid4(),
    )
    assert static_plan.deployment_manager is not None
    assert static_plan.deployment_manager.controller == "s3_cloudfront_release_manager"
    assert verify_architecture_guardrails(static_plan).passed

    # 4. Baseline container_postgres + CI/CD CloudWatch alarm verification step
    baseline = design_architecture(analyze(repos.FASTAPI_POSTGRES), source_analysis_id=uuid4())
    assert baseline.deployment_manager is not None
    assert baseline.deployment_manager.controller == "ecs_deployment_controller"
    assert verify_architecture_guardrails(baseline).passed

    gh = build_cicd_artifact(baseline, target="github_actions", service_name="demo-api")
    assert gh.validation.valid
    assert "Verify CloudWatch rollout alarms" in gh.content
    assert "aws cloudwatch describe-alarms" in gh.content
    assert validate_cicd_artifact("github_actions", gh.content).valid


def test_editor_prunes_rollout_alarms_and_guardrails_block_mutable_ecr_and_mismatch() -> None:
    report = _make_report(services=[_api_service(), _web_service()], stores=["postgresql"])
    plan = recommend_architecture(
        report,
        source_analysis_id=uuid4(),
        workload_profile=WorkloadProfile(
            expected_users=25_000, region="us-east-1", availability_target=99.99
        ),
    )
    assert plan.deployment_manager is not None
    assert any(a.component_id == "web" for a in plan.deployment_manager.rollout_alarms)

    # Removing 'web' prunes web's alarms cleanly
    removed, _, conflicts, _ = apply_edits_and_merge(
        plan,
        chat_ops=[EditOperation(op="remove_component", component_id="web", source="chat")],
    )
    assert not conflicts
    assert removed.deployment_manager is not None
    assert all(a.component_id != "web" for a in removed.deployment_manager.rollout_alarms)
    assert verify_architecture_guardrails(removed).passed

    # Guardrails catch mutable ECR tags
    mutable_ecr = [
        c.model_copy(update={"config": {**c.config, "image_tag_mutability": "MUTABLE"}})
        if c.type == ComponentType.ECR
        else c
        for c in removed.components
    ]
    g_ecr = verify_architecture_guardrails(removed.model_copy(update={"components": mutable_ecr}))
    assert not g_ecr.passed
    assert any("MUTABLE" in v for v in g_ecr.violations)

    # Guardrails catch controller mismatch on BLUE_GREEN rollout
    bad_dm = removed.deployment_manager.model_copy(
        update={"controller": "ecs_deployment_controller"}
    )
    g_ctrl = verify_architecture_guardrails(
        removed.model_copy(update={"deployment_manager": bad_dm})
    )
    assert not g_ctrl.passed
    assert any("aws_codedeploy_blue_green" in v for v in g_ctrl.violations)
