#!/usr/bin/env python3
"""Minimal end-to-end demonstration across container, static_site, and serverless archetypes."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from cloudpilot_ai.architecture import (  # noqa: E402
    CanvasEvent,
    clarify_workload,
    edit_architecture_turn,
    recommend_architecture,
)
from cloudpilot_ai.contracts import (  # noqa: E402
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
from cloudpilot_ai.deployment import build_deployment_artifact  # noqa: E402


def _make_report(method: str, stores: list[str]) -> AnalysisReport:
    return AnalysisReport(
        repository=RepositoryRef(
            owner="acme",
            name=f"demo-{method}",
            branch="main",
            commit_sha="b" * 40,
        ),
        summary=f"Demo {method} workload",
        overall_confidence=0.92,
        services=[
            DetectedService(
                name="app",
                service_type=ServiceType.API if method != "static_site" else ServiceType.WEB,
                language="python" if method != "static_site" else "typescript",
                port=8000 if method != "static_site" else None,
                has_dockerfile=method == "container",
                health_endpoint="/health" if method == "container" else None,
                confidence=0.95,
            )
        ],
        data_stores=[
            DataStore(engine=e, inferred_from="compose.yaml", confidence=0.95)  # type: ignore[arg-type]
            for e in stores
        ],
        recommendation=DeploymentRecommendation(
            method=method,  # type: ignore[arg-type]
            reasoning=f"Recommended {method} deployment",
            services=["app"],
            automated_by_cloudpilot=True,
            confidence=0.95,
        ),
        meta=AnalysisMeta(
            analyzer_version="2.0.0", files_scanned=24, files_skipped=0, duration_ms=12
        ),
    )


def main() -> int:
    outputs: dict[str, object] = {}

    # 1. Baseline (no WorkloadProfile -> fallback_baseline) vs. 10K users + eu-west-1
    baseline_plan = recommend_architecture(
        _make_report("container", ["postgresql"]),
        source_analysis_id=uuid4(),
    )
    wp = clarify_workload("We expect 10K users in eu-west-1 with 99.99% availability and 3x peak")
    assert isinstance(wp, WorkloadProfile)
    c_plan = recommend_architecture(
        _make_report("container", ["postgresql"]),
        source_analysis_id=uuid4(),
        workload_profile=wp,
    )
    c_turn = edit_architecture_turn(
        c_plan,
        chat_message="switch the DB to Aurora",
        canvas_events=[
            CanvasEvent(
                event_type="resource_added",
                resource_id="cache-redis",
                resource_type=ComponentType.ELASTICACHE,
                config={"engine": "redis", "node_type": "cache.t4g.micro"},
                timestamp_seq=2,
            )
        ],
    )
    c_art = build_deployment_artifact(
        c_turn.plan, stack_name="acme-container", network_mode="managed"
    )
    outputs["container_baseline_vs_workload"] = {
        "baseline_cost_usd": baseline_plan.cost.monthly_total,
        "baseline_pricing_sources": {
            line.component_id: line.pricing_source for line in baseline_plan.cost.lines
        },
        "workload_profile": wp.model_dump(),
        "workload_initial_cost_usd": c_plan.cost.monthly_total,
        "workload_updated_cost_usd": c_turn.plan.cost.monthly_total,
        "pricing_sources": {
            line.component_id: line.pricing_source for line in c_turn.plan.cost.lines
        },
        "diff_summary": c_turn.diff_summary,
        "validator": c_art.validation.validator,
        "valid": c_art.validation.valid,
        "deploy_commands": c_art.deploy_commands,
    }

    # 2. Static Site (S3 + CloudFront)
    s_plan = recommend_architecture(_make_report("static_site", []), source_analysis_id=uuid4())
    s_art = build_deployment_artifact(s_plan, stack_name="acme-static")
    outputs["static_site"] = {
        "cost_usd": s_plan.cost.monthly_total,
        "pricing_sources": {line.component_id: line.pricing_source for line in s_plan.cost.lines},
        "validator": s_art.validation.validator,
        "valid": s_art.validation.valid,
    }

    # 3. Serverless (Lambda + DynamoDB, SAM YAML)
    sls_plan = recommend_architecture(
        _make_report("serverless", ["dynamodb"]), source_analysis_id=uuid4()
    )
    sls_art = build_deployment_artifact(sls_plan, stack_name="acme-sls", use_sam=True)
    outputs["serverless"] = {
        "cost_usd": sls_plan.cost.monthly_total,
        "pricing_sources": {line.component_id: line.pricing_source for line in sls_plan.cost.lines},
        "validator": sls_art.validation.validator,
        "valid": sls_art.validation.valid,
    }

    print(json.dumps(outputs, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
