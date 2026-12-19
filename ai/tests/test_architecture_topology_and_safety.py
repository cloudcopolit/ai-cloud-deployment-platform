"""Tests for v1.2 architecture quality: multi-service, multi-server, Nginx, and safety."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest
from cloudpilot_ai.architecture import (
    EditOperation,
    apply_edits_and_merge,
    edit_architecture_turn,
    recommend_architecture,
)
from cloudpilot_ai.contracts import (
    AnalysisMeta,
    AnalysisReport,
    ArchitecturePlan,
    Component,
    ComponentType,
    CostEstimate,
    CostLine,
    DataStore,
    DeploymentRecommendation,
    DeploymentSafetyDesign,
    DetectedService,
    HealthCheckSpec,
    IngressRoute,
    NginxProxySpec,
    NginxUpstream,
    RepositoryRef,
    RollbackSpec,
    RolloutStrategy,
    ScalingSpec,
    SecurityDesign,
    ServiceType,
    TopologyDesign,
    TopologyPattern,
    WorkloadProfile,
)
from cloudpilot_ai.deployment import (
    build_ansible_artifact,
    build_deployment_artifact,
    build_terraform_artifact,
)
from cloudpilot_ai.verification.architecture_guardrails import verify_architecture_guardrails
from pydantic import ValidationError


def _make_report(
    services: list[DetectedService],
    stores: list[str],
    method: str = "container",
) -> AnalysisReport:
    return AnalysisReport(
        repository=RepositoryRef(
            owner="acme", name="cloudshop", branch="main", commit_sha="e" * 40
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
            reasoning="Containerized services detected",
            services=[s.name for s in services],
            automated_by_cloudpilot=True,
            confidence=0.95,
        ),
        meta=AnalysisMeta(
            analyzer_version="2.0.0", files_scanned=25, files_skipped=0, duration_ms=12
        ),
    )


def test_zero_downtime_contract_invariants_and_referential_integrity() -> None:
    rb = RollbackSpec(
        automatic_rollback=True,
        mechanism="ecs_circuit_breaker",
        failure_triggers=["Health check failed"],
    )

    # 1. Recreate cannot claim zero-downtime
    with pytest.raises(ValidationError, match="recreate"):
        DeploymentSafetyDesign(
            zero_downtime_capable=True,
            rollout_strategy=RolloutStrategy.RECREATE,
            rollback=rb,
            db_migration_policy="not_applicable",
        )

    # 2. Rolling with min_healthy=0 / max=100 cannot claim zero-downtime
    with pytest.raises(ValidationError, match="minimum_healthy_percent=100"):
        DeploymentSafetyDesign(
            zero_downtime_capable=True,
            rollout_strategy=RolloutStrategy.ROLLING,
            minimum_healthy_percent=0,
            maximum_percent=100,
            rollback=rb,
            db_migration_policy="expand_and_contract",
        )

    # 3. Draining delay < 10s blocked for zero-downtime
    with pytest.raises(ValidationError, match="deregistration_delay_sec"):
        DeploymentSafetyDesign(
            zero_downtime_capable=True,
            rollout_strategy=RolloutStrategy.ROLLING,
            deregistration_delay_sec=0,
            rollback=rb,
            db_migration_policy="not_applicable",
        )

    # 4. HealthCheckSpec timing & path validation
    with pytest.raises(ValidationError, match="timeout_sec"):
        HealthCheckSpec(component_id="api", port=8000, interval_sec=10, timeout_sec=10)
    with pytest.raises(ValidationError, match="starting with '/'"):
        HealthCheckSpec(component_id="api", port=8000, path="health")

    # 5. ScalingSpec bounds validation
    with pytest.raises(
        ValidationError, match="min_instances <= desired_instances <= max_instances"
    ):
        ScalingSpec(
            component_id="api",
            min_instances=3,
            desired_instances=2,
            max_instances=4,
            placement_strategy="spread_across_az",
        )

    # 6. Unknown component_id in topology rejected by ArchitecturePlan._graph()
    with pytest.raises(ValidationError, match="unknown component 'ghost'"):
        ArchitecturePlan(
            schema_version="1.2",
            source_analysis_id=uuid4(),
            region="us-east-1",
            components=[Component(id="api", type=ComponentType.ECS_SERVICE, rationale="API")],
            topology=TopologyDesign(
                pattern=TopologyPattern.MULTI_INSTANCE_HA,
                summary="Test",
                multi_service=False,
                multi_server=False,
                ingress_routes=[
                    IngressRoute(
                        priority=10,
                        match_type="default",
                        path_pattern="/*",
                        target_component_id="ghost",
                        target_port=8000,
                    )
                ],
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


def test_multi_service_topology_routing_and_terraform_output() -> None:
    report = _make_report(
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
            ),
            DetectedService(
                name="web",
                service_type=ServiceType.WEB,
                language="typescript",
                framework="nextjs",
                port=3000,
                has_dockerfile=True,
                health_endpoint="/",
                confidence=0.95,
            ),
            DetectedService(
                name="worker",
                service_type=ServiceType.WORKER,
                language="python",
                has_dockerfile=True,
                confidence=0.9,
            ),
        ],
        stores=["postgresql", "redis", "sqs"],
    )
    wp = WorkloadProfile(expected_users=20_000, peak_to_avg_ratio=3.0, region="us-east-1")
    plan = recommend_architecture(report, source_analysis_id=uuid4(), workload_profile=wp)

    assert plan.schema_version == "1.2"
    assert plan.topology is not None
    assert plan.deployment_safety is not None
    assert plan.topology.pattern == TopologyPattern.MULTI_SERVICE_ALB
    assert plan.topology.multi_service is True
    assert plan.topology.multi_server is True

    # ALB path routing splits /api/* -> api and /* -> web
    routes_by_target = {r.target_component_id: r for r in plan.topology.ingress_routes}
    assert routes_by_target["api"].path_pattern == "/api/*"
    assert routes_by_target["api"].match_type == "path"
    assert routes_by_target["web"].path_pattern == "/*"
    assert routes_by_target["web"].match_type == "default"
    assert "worker" not in routes_by_target

    # Service-to-service discovery & worker queue scaling
    assert any(
        link.source_component_id == "web"
        and link.target_component_id == "api"
        and link.discovery == "ecs_service_connect"
        for link in plan.topology.service_links
    )
    scaling_by_id = {s.component_id: s for s in plan.topology.scaling}
    assert scaling_by_id["worker"].scaling_metric == "sqs_queue_depth"
    assert scaling_by_id["api"].session_state_store == "redis_elasticache"

    # Zero-downtime safety + Terraform multi-target-group output
    assert plan.deployment_safety.zero_downtime_capable is True
    assert plan.deployment_safety.minimum_healthy_percent == 100
    assert plan.deployment_safety.maximum_percent == 200
    assert plan.deployment_safety.db_migration_policy == "expand_and_contract"

    tf = build_terraform_artifact(plan)
    assert tf.validation.valid
    assert 'resource "aws_lb_listener_rule"' in tf.template_yaml
    assert 'values = ["/api/*"]' in tf.template_yaml
    assert "deregistration_delay = 30" in tf.template_yaml
    assert "deployment_minimum_healthy_percent = 100" in tf.template_yaml
    assert "deployment_maximum_percent         = 200" in tf.template_yaml
    assert "deployment_circuit_breaker" in tf.template_yaml

    cfn = build_deployment_artifact(plan)
    assert cfn.validation.valid
    assert "DeploymentConfiguration:" in cfn.template_yaml
    assert "DeploymentCircuitBreaker:" in cfn.template_yaml
    assert verify_architecture_guardrails(plan, artifact=tf).passed


def test_one_app_multiple_servers_ha_and_blue_green_rollout() -> None:
    report = _make_report(
        services=[
            DetectedService(
                name="orders-api",
                service_type=ServiceType.API,
                language="go",
                port=8080,
                has_dockerfile=True,
                health_endpoint="/healthz",
                confidence=0.96,
            )
        ],
        stores=["postgresql"],
    )
    wp = WorkloadProfile(
        expected_users=25_000,
        peak_to_avg_ratio=3.0,
        region="eu-west-1",
        availability_target=99.99,
    )
    plan = recommend_architecture(report, source_analysis_id=uuid4(), workload_profile=wp)

    assert plan.topology is not None
    assert plan.deployment_safety is not None
    assert plan.topology.pattern == TopologyPattern.MULTI_INSTANCE_HA
    assert plan.topology.multi_service is False
    assert plan.topology.multi_server is True

    spec = plan.topology.scaling[0]
    assert spec.min_instances == 3
    assert spec.desired_instances == 3
    assert spec.max_instances == 9
    assert spec.availability_zones == 2
    assert spec.placement_strategy == "spread_across_az"
    assert spec.stateless_required is True
    assert spec.shared_storage_note is not None
    assert "local disk" in spec.shared_storage_note

    assert plan.deployment_safety.zero_downtime_capable is True
    assert plan.deployment_safety.rollout_strategy == RolloutStrategy.BLUE_GREEN
    assert plan.deployment_safety.rollback.mechanism == "alb_target_group_revert"
    assert plan.deployment_safety.health_checks[0].path == "/healthz"
    assert verify_architecture_guardrails(plan).passed


def test_single_server_nginx_topology_ansible_and_terraform() -> None:
    report = _make_report(
        services=[
            DetectedService(
                name="app",
                service_type=ServiceType.API,
                language="python",
                framework="fastapi",
                port=8000,
                has_dockerfile=True,
                health_endpoint="/health",
                confidence=0.95,
            )
        ],
        stores=["postgresql"],
    )
    plan = recommend_architecture(
        report,
        source_analysis_id=uuid4(),
        hosting_mode="single_server_nginx",
    )

    types = {c.type for c in plan.components}
    assert ComponentType.EC2 in types
    assert ComponentType.NGINX in types
    assert plan.topology is not None
    assert plan.topology.pattern == TopologyPattern.SINGLE_SERVER_NGINX
    assert plan.topology.reverse_proxy is not None
    assert plan.topology.reverse_proxy.mode == "single_server_reverse_proxy"
    assert plan.topology.reverse_proxy.upstreams[0].backends == [
        "127.0.0.1:8000",
        "127.0.0.1:8001",
    ]
    assert plan.topology.reverse_proxy.zero_downtime_reload_cmd == "nginx -t && nginx -s reload"

    assert plan.deployment_safety is not None
    assert plan.deployment_safety.zero_downtime_capable is True
    assert plan.deployment_safety.rollout_strategy == RolloutStrategy.NGINX_RELOAD
    assert plan.deployment_safety.rollback.mechanism == "nginx_upstream_revert"

    assert plan.topology.reverse_proxy.tls_min_version == "TLSv1.2"
    assert plan.topology.reverse_proxy.hsts_enabled is True
    assert plan.topology.reverse_proxy.cert_auto_renew is True
    assert plan.topology.reverse_proxy.http_to_https_redirect is True

    # Contradictory TLS config rejected
    with pytest.raises(ValidationError, match="tls_termination='none'"):
        NginxProxySpec(
            mode="single_server_reverse_proxy",
            tls_termination="none",
            http_to_https_redirect=True,
            upstreams=[
                NginxUpstream(
                    name="app_up",
                    target_component_id="app",
                    backends=["127.0.0.1:8000"],
                )
            ],
        )

    ans = build_ansible_artifact(plan)
    assert ans.validation.valid
    assert "nginx" in ans.template_yaml
    assert "certbot" in ans.template_yaml
    assert "python3-certbot-nginx" in ans.template_yaml
    assert "certbot.timer" in ans.template_yaml
    assert "listen 443 ssl;" in ans.template_yaml
    assert "http2 on;" in ans.template_yaml
    assert "ssl_protocols TLSv1.2 TLSv1.3;" in ans.template_yaml
    assert "return 301 https://$host$request_uri;" in ans.template_yaml
    assert "Strict-Transport-Security" in ans.template_yaml
    assert "/etc/nginx/sites-available/cloudpilot.conf" in ans.template_yaml
    assert "upstream app_upstream" in ans.template_yaml
    assert "127.0.0.1:8000:8000" in ans.template_yaml
    assert "nginx -t && nginx -s reload" in ans.template_yaml

    # Self-signed dev HTTPS mode emits OpenSSL cert generation + local cert paths
    dev_proxy = plan.topology.reverse_proxy.model_copy(
        update={"tls_termination": "self_signed_dev"}
    )
    dev_plan = plan.model_copy(
        update={"topology": plan.topology.model_copy(update={"reverse_proxy": dev_proxy})}
    )
    dev_ans = build_ansible_artifact(dev_plan)
    assert dev_ans.validation.valid
    assert "openssl req -x509" in dev_ans.template_yaml
    assert "/etc/ssl/certs/cloudpilot.crt" in dev_ans.template_yaml

    tf = build_terraform_artifact(plan)
    assert tf.validation.valid
    assert 'resource "aws_instance" "app"' in tf.template_yaml
    assert 'resource "aws_security_group" "nginx_sg"' in tf.template_yaml
    assert verify_architecture_guardrails(plan, artifact=tf).passed


def test_editor_prunes_topology_and_syncs_scaling_and_guardrails_block_unsafe_rollout() -> None:
    report = _make_report(
        services=[
            DetectedService(
                name="api",
                service_type=ServiceType.API,
                language="python",
                port=8000,
                has_dockerfile=True,
                health_endpoint="/health",
                confidence=0.95,
            ),
            DetectedService(
                name="web",
                service_type=ServiceType.WEB,
                language="typescript",
                port=3000,
                has_dockerfile=True,
                confidence=0.95,
            ),
        ],
        stores=["postgresql"],
    )
    plan = recommend_architecture(report, source_analysis_id=uuid4())

    # 1. Scale via chat -> syncs ScalingSpec so guardrails stay green
    turn = edit_architecture_turn(plan, chat_message="scale ecs to 4")
    assert turn.plan.topology is not None
    assert turn.plan.topology.multi_server is True
    assert all(s.desired_instances == 4 for s in turn.plan.topology.scaling)
    assert verify_architecture_guardrails(turn.plan).passed

    # 2. Removing 'web' prunes dangling routes, links, scaling, health checks cleanly
    merged, _, conflicts, _ = apply_edits_and_merge(
        turn.plan,
        chat_ops=[EditOperation(op="remove_component", component_id="web", source="chat")],
    )
    assert not conflicts
    assert merged.topology is not None
    assert all(r.target_component_id != "web" for r in merged.topology.ingress_routes)
    assert all(s.component_id != "web" for s in merged.topology.scaling)
    assert merged.deployment_safety is not None
    assert all(hc.component_id != "web" for hc in merged.deployment_safety.health_checks)
    assert verify_architecture_guardrails(merged).passed

    # 3. Guardrails catch unsafe deployment_minimum_healthy_percent=0 override on ECS component
    unsafe_comps = [
        c.model_copy(
            update={"config": {**c.config, "deployment_minimum_healthy_percent": 0}}
        )
        if c.type == ComponentType.ECS_SERVICE
        else c
        for c in merged.components
    ]
    unsafe_plan = merged.model_copy(update={"components": unsafe_comps})
    guard = verify_architecture_guardrails(unsafe_plan)
    assert not guard.passed
    assert any("deployment_minimum_healthy_percent=0" in v for v in guard.violations)


def test_opentofu_stack_enforces_zero_downtime_and_contracts_stay_in_sync() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    service_tf = (
        repo_root / "infrastructure" / "opentofu" / "stacks" / "container-postgres" / "service.tf"
    ).read_text(encoding="utf-8")
    alb_tf = (
        repo_root / "infrastructure" / "opentofu" / "stacks" / "container-postgres" / "alb.tf"
    ).read_text(encoding="utf-8")
    assert "deployment_minimum_healthy_percent = 100" in service_tf
    assert "deployment_maximum_percent         = 200" in service_tf
    assert "deployment_circuit_breaker" in service_tf
    assert "rollback = true" in service_tf
    assert "deregistration_delay = 30" in alb_tf

    # Mirror parity check
    src_contracts = (repo_root / "ai" / "src" / "cloudpilot_ai" / "contracts.py").read_text(
        encoding="utf-8"
    )
    ctx_contracts = (repo_root / "project_context" / "contracts" / "ai_contracts.py").read_text(
        encoding="utf-8"
    )
    assert src_contracts == ctx_contracts
