#!/usr/bin/env python3
"""Minimal end-to-end demonstration: Phase 1 -> Phase 2 -> Phase 3 -> Phase 4 YAML."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from cloudpilot_ai.architecture import CanvasEvent, edit_architecture_turn, recommend_architecture  # noqa: E402
from cloudpilot_ai.contracts import (  # noqa: E402
    AnalysisMeta,
    AnalysisReport,
    ComponentType,
    DataStore,
    DeploymentRecommendation,
    DetectedService,
    RepositoryRef,
    ServiceType,
)
from cloudpilot_ai.deployment import build_deployment_artifact  # noqa: E402


def main() -> int:
    report = AnalysisReport(
        repository=RepositoryRef(
            owner="acme",
            name="fastapi-orders",
            branch="main",
            commit_sha="b" * 40,
        ),
        summary="FastAPI orders API with PostgreSQL",
        overall_confidence=0.92,
        services=[
            DetectedService(
                name="orders-api",
                service_type=ServiceType.API,
                language="python",
                framework="fastapi",
                port=8000,
                has_dockerfile=True,
                health_endpoint="/health",
                confidence=0.95,
            )
        ],
        data_stores=[DataStore(engine="postgresql", inferred_from="compose.yaml", confidence=0.95)],
        recommendation=DeploymentRecommendation(
            method="container",
            reasoning="Containerized HTTP API with PostgreSQL",
            services=["orders-api"],
            automated_by_cloudpilot=True,
            confidence=0.95,
        ),
        meta=AnalysisMeta(
            analyzer_version="2.0.0", files_scanned=32, files_skipped=2, duration_ms=21
        ),
    )

    plan = recommend_architecture(report, source_analysis_id=uuid4(), region="us-east-1")
    turn = edit_architecture_turn(
        plan,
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
    artifact = build_deployment_artifact(turn.plan, stack_name="acme-orders-prod", use_sam=False)
    print(
        json.dumps(
            {
                "initial_cost_usd": plan.cost.monthly_total,
                "updated_cost_usd": turn.plan.cost.monthly_total,
                "components": [f"{c.id}:{c.type.value}" for c in turn.plan.components],
                "diff_summary": turn.diff_summary,
                "validation": artifact.validation.model_dump(),
                "deploy_commands": artifact.deploy_commands,
                "yaml_preview_lines": artifact.template_yaml.splitlines()[:25],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
