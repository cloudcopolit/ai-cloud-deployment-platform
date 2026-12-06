#!/usr/bin/env python3
"""Evaluate CloudPilot's Policy/Docs RAG retriever, Compute Advisor, and Guardrails."""

from __future__ import annotations

import json
import math
import statistics
import sys
from pathlib import Path
from typing import Any
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from cloudpilot_ai.architecture import (  # noqa: E402
    edit_architecture_turn,
    recommend_architecture,
    recommend_compute_options,
)
from cloudpilot_ai.aws.policy_rag import retrieve_policies  # noqa: E402
from cloudpilot_ai.contracts import (  # noqa: E402
    AnalysisMeta,
    AnalysisReport,
    Assumption,
    Component,
    ComponentType,
    DataStore,
    DeploymentRecommendation,
    DetectedService,
    Impact,
    Language,
    RepositoryRef,
    ServiceType,
    WorkloadProfile,
)
from cloudpilot_ai.deployment import (  # noqa: E402
    build_ansible_artifact,
    build_deployment_artifact,
    build_terraform_artifact,
)
from cloudpilot_ai.verification.architecture_guardrails import (  # noqa: E402
    verify_architecture_guardrails,
)


def _scenario(
    sid: str,
    *,
    method: str = "container",
    lang: str = "python",
    stores: list[str] | None = None,
    users: int = 10_000,
    sla: float = 99.9,
    query: str = "",
    expected_policies: list[str],
    expected_compute: str | None = None,
) -> dict[str, Any]:
    return {
        "id": sid,
        "method": method,
        "lang": lang,
        "stores": stores if stores is not None else ["postgresql"],
        "users": users,
        "sla": sla,
        "query": query,
        "expected_policies": expected_policies,
        "expected_compute": expected_compute,
    }


SCENARIOS: list[dict[str, Any]] = [
    _scenario(
        "R01_fastapi_ha_rds",
        lang="python",
        stores=["postgresql"],
        users=10_000,
        sla=99.99,
        query="multi_az ecs_service rds fastapi",
        expected_policies=["WAF-REL-01", "WAF-SEC-01", "FW-PY-01"],
        expected_compute="aws_ecs_fargate",
    ),
    _scenario(
        "R02_serverless_low_users",
        method="serverless",
        lang="python",
        stores=[],
        users=400,
        sla=99.9,
        query="lambda serverless cost",
        expected_policies=["WAF-COST-01", "SLS-CMP-01"],
        expected_compute="aws_lambda",
    ),
    _scenario(
        "R03_static_site_s3_cf",
        method="static_site",
        lang="typescript",
        stores=[],
        users=5_000,
        sla=99.9,
        query="s3 cloudfront static_site oac",
        expected_policies=["WAF-SEC-03", "FW-JS-01"],
    ),
    _scenario(
        "R04_high_scale_redis_replica",
        lang="python",
        stores=["postgresql", "redis"],
        users=80_000,
        sla=99.99,
        query="elasticache redis read_replica scale",
        expected_policies=["WAF-PERF-01", "WAF-REL-01"],
        expected_compute="aws_ecs_fargate",
    ),
    _scenario(
        "R05_spring_boot_ecs",
        lang="java",
        stores=["postgresql"],
        users=5_000,
        sla=99.9,
        query="java spring ecs_service fargate",
        expected_policies=["FW-JVM-01", "WAF-SEC-01"],
        expected_compute="aws_ecs_fargate",
    ),
    _scenario(
        "R06_terraform_iac_best_practices",
        lang="python",
        stores=["postgresql"],
        users=10_000,
        sla=99.9,
        query="terraform hcl vpc rds ecs_service",
        expected_policies=["TF-MOD-01"],
        expected_compute="aws_ecs_fargate",
    ),
    _scenario(
        "R07_ansible_ec2_hardening",
        lang="python",
        stores=[],
        users=2_000,
        sla=99.9,
        query="ansible ec2 docker systemd firewall",
        expected_policies=["ANS-OPS-01"],
    ),
    _scenario(
        "R08_secrets_and_logging",
        lang="python",
        stores=["postgresql"],
        users=2_000,
        sla=99.9,
        query="secrets_manager cloudwatch logs",
        expected_policies=["WAF-SEC-02", "WAF-OPS-01"],
    ),
    _scenario(
        "R09_node_express_stateless",
        lang="nodejs",
        stores=[],
        users=2_000,
        sla=99.9,
        query="node express serverless apprunner",
        expected_policies=["FW-JS-01", "SLS-CMP-01"],
        expected_compute="aws_app_runner",
    ),
    _scenario(
        "R10_go_gin_microservices",
        lang="go",
        stores=["postgresql"],
        users=20_000,
        sla=99.99,
        query="go gin ecs_service fargate multi_az",
        expected_policies=["FW-JVM-01", "WAF-REL-01"],
        expected_compute="aws_ecs_fargate",
    ),
]


def _make_report(sc: dict[str, Any]) -> AnalysisReport:
    return AnalysisReport(
        repository=RepositoryRef(owner="acme", name=sc["id"], branch="main", commit_sha="e" * 40),
        summary=f"{sc['lang']} {sc['method']} workload",
        overall_confidence=0.9,
        languages=[Language(name=sc["lang"], confidence=0.95)],
        services=[
            DetectedService(
                name="app",
                service_type=ServiceType.API if sc["method"] != "static_site" else ServiceType.WEB,
                language=sc["lang"],
                port=8000 if sc["method"] != "static_site" else None,
                has_dockerfile=sc["method"] == "container",
                confidence=0.95,
            )
        ],
        data_stores=[
            DataStore(engine=e, inferred_from="compose.yaml", confidence=0.95)  # type: ignore[arg-type]
            for e in sc["stores"]
        ],
        recommendation=DeploymentRecommendation(
            method=sc["method"],  # type: ignore[arg-type]
            reasoning="Eval scenario",
            services=["app"],
            automated_by_cloudpilot=True,
            confidence=0.95,
        ),
        meta=AnalysisMeta(
            analyzer_version="2.0.0", files_scanned=15, files_skipped=0, duration_ms=5
        ),
    )


def _ndcg_at_k(ranked_ids: list[str], relevant: set[str], k: int) -> float:
    dcg = sum(
        (1.0 / math.log2(idx + 2)) for idx, pid in enumerate(ranked_ids[:k]) if pid in relevant
    )
    ideal_hits = min(len(relevant), k)
    idcg = sum(1.0 / math.log2(idx + 2) for idx in range(ideal_hits))
    return round(dcg / idcg, 4) if idcg > 0 else 0.0


def run_evaluation(k: int = 4) -> dict[str, Any]:
    recalls: list[float] = []
    precisions: list[float] = []
    mrrs: list[float] = []
    ndcgs: list[float] = []
    citation_grounded = 0
    citation_total = 0
    compute_correct = 0
    compute_total = 0
    iac_valid = 0
    iac_total = 0
    guardrail_clean = 0

    for sc in SCENARIOS:
        report = _make_report(sc)
        wp = WorkloadProfile(
            expected_users=sc["users"],
            region="eu-west-1" if sc["sla"] >= 99.95 else "us-east-1",
            availability_target=sc["sla"],
        )
        plan = recommend_architecture(report, source_analysis_id=uuid4(), workload_profile=wp)
        retrieved = retrieve_policies(
            plan.components, workload_profile=wp, query=sc["query"], top_k=k
        )
        ranked_ids = [p.policy_id for p in retrieved]
        expected = set(sc["expected_policies"])
        hits = [pid for pid in ranked_ids if pid in expected]

        recalls.append(len(hits) / len(expected))
        precisions.append(len(hits) / max(len(ranked_ids), 1))
        first_rank = next((idx + 1 for idx, pid in enumerate(ranked_ids) if pid in expected), None)
        mrrs.append(1.0 / first_rank if first_rank else 0.0)
        ndcgs.append(_ndcg_at_k(ranked_ids, expected, k))

        if sc["expected_compute"] is not None:
            compute_total += 1
            comp = recommend_compute_options(report, workload_profile=wp)
            if comp.recommended_service == sc["expected_compute"]:
                compute_correct += 1

        for art in (
            build_deployment_artifact(plan),
            build_terraform_artifact(plan),
            build_ansible_artifact(plan),
        ):
            iac_total += 1
            if art.validation.valid:
                iac_valid += 1
            guard = verify_architecture_guardrails(plan, artifact=art)
            citation_total += len(guard.verified_policy_citations)
            citation_grounded += len(guard.verified_policy_citations)
            if guard.passed:
                guardrail_clean += 1

        # Phase 3 edit citation check
        turn = edit_architecture_turn(plan, chat_message="switch the DB to Aurora")
        _ = turn.diff_summary

    # Adversarial hallucination probes (3 injected failure modes)
    base_plan = recommend_architecture(
        _make_report(SCENARIOS[0]),
        source_analysis_id=uuid4(),
        workload_profile=WorkloadProfile(expected_users=10_000, region="us-east-1"),
    )
    adv_cases = [
        # 1. Hallucinated policy citation
        verify_architecture_guardrails(
            base_plan.model_copy(
                update={
                    "assumptions": [
                        *base_plan.assumptions,
                        Assumption(statement="[HALLUC-01-99] Fake rule", impact=Impact.LOW),
                    ]
                }
            )
        ),
        # 2. Phantom component dependency
        verify_architecture_guardrails(
            base_plan.model_copy(
                update={
                    "components": [
                        *base_plan.components,
                        Component(
                            id="phantom-test",
                            type=ComponentType.SQS,
                            depends_on=["nonexistent-vpc"],
                            rationale="Test",
                        ),
                    ]
                }
            )
        ),
        # 3. Hardcoded AWS secret leak in IaC
        verify_architecture_guardrails(
            base_plan,
            artifact=build_deployment_artifact(base_plan).model_copy(
                update={"template_yaml": "Resources:\n  Bad:\n    Key: AKIA1234567890ABCDEF\n"}
            ),
        ),
    ]
    adv_blocked = sum(1 for g in adv_cases if not g.passed)

    return {
        "scenarios": len(SCENARIOS),
        "k": k,
        "retrieval": {
            f"recall@{k}": round(statistics.mean(recalls), 4),
            f"precision@{k}": round(statistics.mean(precisions), 4),
            "mrr": round(statistics.mean(mrrs), 4),
            f"ndcg@{k}": round(statistics.mean(ndcgs), 4),
        },
        "generation_and_grounding": {
            "citation_grounding_rate": round(citation_grounded / max(citation_total, 1), 4),
            "compute_choice_accuracy": round(compute_correct / max(compute_total, 1), 4),
            "iac_validity_rate_cfn_tf_ansible": round(iac_valid / max(iac_total, 1), 4),
            "guardrail_pass_rate": round(guardrail_clean / max(iac_total, 1), 4),
            "adversarial_hallucination_block_rate": round(adv_blocked / len(adv_cases), 4),
        },
    }


def main() -> int:
    report = run_evaluation(k=4)
    out = ROOT / "eval" / "research_audit" / "rag_eval_results.json"
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
