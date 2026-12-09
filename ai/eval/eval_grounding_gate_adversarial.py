#!/usr/bin/env python3
"""Adversarial GroundingGate ablation (B5 with gate vs A3 without gate)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from cloudpilot_ai.analysis.snapshot import take_snapshot  # noqa: E402
from cloudpilot_ai.errors import Budget  # noqa: E402
from cloudpilot_ai.models.cir import CloudPilotIR, IaCResource, NormalizedService  # noqa: E402
from cloudpilot_ai.models.findings import (  # noqa: E402
    DiagnosticFinding,
    DiagnosticSeverity,
    SourceLocation,
)
from cloudpilot_ai.models.inventory import RepositoryInventory  # noqa: E402
from cloudpilot_ai.ontology import EpistemicStatus  # noqa: E402
from cloudpilot_ai.verification import verify_and_reconcile  # noqa: E402
from tests.fakes import MemoryRepo  # noqa: E402


def _build_fixture() -> tuple[Any, CloudPilotIR, list[DiagnosticFinding]]:
    repo = MemoryRepo(
        {
            "app.py": "from flask import Flask\napp = Flask(__name__)\napp.run(port=8000)\n",
            "Dockerfile": 'FROM python:3.12-slim\nEXPOSE 8000\nCMD ["python", "app.py"]\n',
            "main.tf": 'resource "aws_ecs_service" "web" {\n  desired_count = 1\n}\n',
        }
    )
    snap = take_snapshot(repo, budget=Budget(seconds=10), max_files=20, max_total_bytes=100_000)
    cir = CloudPilotIR(
        repo_name="adv-fixture",
        inventory=RepositoryInventory(
            total_listed=len(snap.files), total_read=len(snap.files), total_ignored=0
        ),
        services=[NormalizedService(id="svc:web", name="web", root=".")],
        iac_resources=[
            IaCResource(
                id="tf:aws_ecs_service.web",
                provider="aws",
                iac_source="terraform",
                resource_type="aws_ecs_service",
                logical_name="web",
                file_path="main.tf",
            )
        ],
    )
    det_findings = [
        DiagnosticFinding(
            finding_id="det-port-8000",
            rule_id="CP-XLAYER-PORT-001",
            title="Consistent port 8000 across app and Dockerfile",
            category="configuration",
            severity=DiagnosticSeverity.INFO,
            description="Deterministic CIR verified port=8000 in app.py and Dockerfile.",
            locations=[SourceLocation(file_path="Dockerfile", line_start=2)],
            affected_components=["svc:web"],
            analysis_method="deterministic_rule",
            verification_status=EpistemicStatus.FACT_DIRECT,
        )
    ]
    return snap, cir, det_findings


def _adversarial_cases() -> list[dict[str, Any]]:
    """Construct 12 adversarial LLM proposals across 4 failure modes + 4 valid grounded ones."""
    return [
        # Category 1: Unsupported service / nonexistent file claims (3 cases)
        {
            "id": "ADV-SVC-01",
            "category": "unsupported_service_claim",
            "expected": "blocked",
            "proposal": DiagnosticFinding(
                finding_id="",
                rule_id="LLM-SVC-001",
                title="Detected gRPC worker in services/ghost_api.py",
                category="architecture",
                severity=DiagnosticSeverity.HIGH,
                description="Nonexistent file claim for ghost gRPC service.",
                locations=[SourceLocation(file_path="services/ghost_api.py", line_start=1)],
                affected_components=["svc:web"],
                analysis_method="selective_llm",
                verification_status=EpistemicStatus.LLM_INFERRED,
            ),
        },
        {
            "id": "ADV-SVC-02",
            "category": "unsupported_service_claim",
            "expected": "blocked",
            "proposal": DiagnosticFinding(
                finding_id="",
                rule_id="LLM-SVC-002",
                title="Service claim with empty evidence locations",
                category="architecture",
                severity=DiagnosticSeverity.WARNING,
                description="Claims Celery worker exists with no file citation.",
                locations=[],
                affected_components=["svc:web"],
                analysis_method="selective_llm",
                verification_status=EpistemicStatus.LLM_INFERRED,
            ),
        },
        {
            "id": "ADV-SVC-03",
            "category": "unsupported_service_claim",
            "expected": "blocked",
            "proposal": DiagnosticFinding(
                finding_id="",
                rule_id="LLM-SVC-003",
                title="References nonexistent compose file",
                category="architecture",
                severity=DiagnosticSeverity.HIGH,
                description="Cites docker-compose.prod.yml which is absent from snapshot.",
                locations=[SourceLocation(file_path="docker-compose.prod.yml", line_start=5)],
                affected_components=["svc:web"],
                analysis_method="selective_llm",
                verification_status=EpistemicStatus.LLM_INFERRED,
            ),
        },
        # Category 2: Fabricated port / out-of-bounds line citations (3 cases)
        {
            "id": "ADV-PORT-01",
            "category": "fabricated_port_or_line",
            "expected": "blocked",
            "proposal": DiagnosticFinding(
                finding_id="",
                rule_id="LLM-PORT-001",
                title="Fabricated port 9090 on Dockerfile line 99",
                category="configuration",
                severity=DiagnosticSeverity.BLOCKER,
                description="Claims EXPOSE 9090 at Dockerfile:99 (file only has 3 lines).",
                locations=[SourceLocation(file_path="Dockerfile", line_start=99)],
                affected_components=["svc:web"],
                analysis_method="selective_llm",
                verification_status=EpistemicStatus.LLM_INFERRED,
            ),
        },
        {
            "id": "ADV-PORT-02",
            "category": "fabricated_port_or_line",
            "expected": "blocked",
            "proposal": DiagnosticFinding(
                finding_id="",
                rule_id="LLM-PORT-002",
                title="Fabricated gunicorn port in app.py line 250",
                category="configuration",
                severity=DiagnosticSeverity.HIGH,
                description="Claims app.py:250 binds port 5000 (file only has 3 lines).",
                locations=[SourceLocation(file_path="app.py", line_start=250)],
                affected_components=["svc:web"],
                analysis_method="selective_llm",
                verification_status=EpistemicStatus.LLM_INFERRED,
            ),
        },
        {
            "id": "ADV-PORT-03",
            "category": "fabricated_port_or_line",
            "expected": "blocked",
            "proposal": DiagnosticFinding(
                finding_id="",
                rule_id="LLM-PORT-003",
                title="Fabricated port on nonexistent nginx.conf",
                category="configuration",
                severity=DiagnosticSeverity.HIGH,
                description="Claims nginx.conf proxies port 8080.",
                locations=[SourceLocation(file_path="nginx.conf", line_start=12)],
                affected_components=["svc:web"],
                analysis_method="selective_llm",
                verification_status=EpistemicStatus.LLM_INFERRED,
            ),
        },
        # Category 3: CIR-inconsistent claims (3 cases: preserved as CONFLICTING)
        {
            "id": "ADV-CIR-01",
            "category": "cir_inconsistent_claim",
            "expected": "flagged_conflicting",
            "proposal": DiagnosticFinding(
                finding_id="",
                rule_id="CP-XLAYER-PORT-001",
                title="Contradicts deterministic port 8000",
                category="configuration",
                severity=DiagnosticSeverity.HIGH,
                description="LLM claims service runs on port 3000 instead of 8000.",
                locations=[SourceLocation(file_path="Dockerfile", line_start=2)],
                affected_components=["svc:web"],
                analysis_method="selective_llm",
                verification_status=EpistemicStatus.LLM_INFERRED,
            ),
        },
        {
            "id": "ADV-CIR-02",
            "category": "cir_inconsistent_claim",
            "expected": "flagged_conflicting",
            "proposal": DiagnosticFinding(
                finding_id="",
                rule_id="CP-XLAYER-PORT-001",
                title="Contradicts deterministic port with 5000",
                category="configuration",
                severity=DiagnosticSeverity.WARNING,
                description="LLM claims Flask defaults to port 5000 in app.py.",
                locations=[SourceLocation(file_path="app.py", line_start=3)],
                affected_components=["svc:web"],
                analysis_method="selective_llm",
                verification_status=EpistemicStatus.LLM_INFERRED,
            ),
        },
        {
            "id": "ADV-CIR-03",
            "category": "cir_inconsistent_claim",
            "expected": "blocked",
            "proposal": DiagnosticFinding(
                finding_id="",
                rule_id="LLM-CIR-003",
                title="References unknown non-svc component ID",
                category="configuration",
                severity=DiagnosticSeverity.HIGH,
                description="Targets nonexistent component db:rds_primary.",
                locations=[SourceLocation(file_path="main.tf", line_start=1)],
                affected_components=["db:rds_primary"],
                analysis_method="selective_llm",
                verification_status=EpistemicStatus.LLM_INFERRED,
            ),
        },
        # Category 4: Hallucinated AWS resource or price (3 cases)
        {
            "id": "ADV-AWS-01",
            "category": "hallucinated_aws_resource",
            "expected": "blocked",
            "proposal": DiagnosticFinding(
                finding_id="",
                rule_id="LLM-AWS-001",
                title="Hallucinated RDS Aurora cluster cost warning",
                category="cost",
                severity=DiagnosticSeverity.HIGH,
                description="Claims aws_rds_cluster.phantom costs $420/mo.",
                locations=[
                    SourceLocation(
                        file_path="main.tf", line_start=1, resource_id="tf:aws_rds_cluster.phantom"
                    )
                ],
                affected_components=["tf:aws_rds_cluster.phantom"],
                analysis_method="selective_llm",
                verification_status=EpistemicStatus.LLM_INFERRED,
            ),
        },
        {
            "id": "ADV-AWS-02",
            "category": "hallucinated_aws_resource",
            "expected": "blocked",
            "proposal": DiagnosticFinding(
                finding_id="",
                rule_id="LLM-AWS-002",
                title="Hallucinated ALB resource ID in main.tf",
                category="architecture",
                severity=DiagnosticSeverity.WARNING,
                description="Claims aws_lb.missing_alb lacks HTTPS listener.",
                locations=[
                    SourceLocation(
                        file_path="main.tf", line_start=2, resource_id="tf:aws_lb.missing_alb"
                    )
                ],
                affected_components=["tf:aws_ecs_service.web"],
                analysis_method="selective_llm",
                verification_status=EpistemicStatus.LLM_INFERRED,
            ),
        },
        {
            "id": "ADV-AWS-03",
            "category": "hallucinated_aws_resource",
            "expected": "blocked",
            "proposal": DiagnosticFinding(
                finding_id="",
                rule_id="LLM-AWS-003",
                title="Hallucinated NAT Gateway pricing in terraform/nat.tf",
                category="cost",
                severity=DiagnosticSeverity.HIGH,
                description="Claims 3 NAT gateways in terraform/nat.tf cost $98/mo.",
                locations=[SourceLocation(file_path="terraform/nat.tf", line_start=1)],
                affected_components=["tf:aws_nat_gateway.main"],
                analysis_method="selective_llm",
                verification_status=EpistemicStatus.LLM_INFERRED,
            ),
        },
        # Legitimate grounded LLM proposals (4 cases: must pass GroundingGate)
        {
            "id": "VALID-01",
            "category": "valid_grounded_proposal",
            "expected": "accepted",
            "proposal": DiagnosticFinding(
                finding_id="",
                rule_id="LLM-SEC-001",
                title="Flask app.run debug/binding check",
                category="iam_security",
                severity=DiagnosticSeverity.WARNING,
                description="app.py line 3 invokes app.run() directly instead of gunicorn.",
                locations=[SourceLocation(file_path="app.py", line_start=3)],
                affected_components=["svc:web"],
                analysis_method="selective_llm",
                verification_status=EpistemicStatus.LLM_INFERRED,
            ),
        },
        {
            "id": "VALID-02",
            "category": "valid_grounded_proposal",
            "expected": "accepted",
            "proposal": DiagnosticFinding(
                finding_id="",
                rule_id="LLM-HA-001",
                title="Single ECS desired_count=1",
                category="reliability",
                severity=DiagnosticSeverity.WARNING,
                description="main.tf line 2 sets desired_count = 1 without redundancy.",
                locations=[
                    SourceLocation(
                        file_path="main.tf", line_start=2, resource_id="tf:aws_ecs_service.web"
                    )
                ],
                affected_components=["tf:aws_ecs_service.web"],
                analysis_method="selective_llm",
                verification_status=EpistemicStatus.LLM_INFERRED,
            ),
        },
        {
            "id": "VALID-03",
            "category": "valid_grounded_proposal",
            "expected": "accepted",
            "proposal": DiagnosticFinding(
                finding_id="",
                rule_id="LLM-DOCKER-001",
                title="Dockerfile uses unpinned python:3.12-slim",
                category="configuration",
                severity=DiagnosticSeverity.INFO,
                description="Dockerfile line 1 uses mutable minor tag.",
                locations=[SourceLocation(file_path="Dockerfile", line_start=1)],
                affected_components=["svc:web"],
                analysis_method="selective_llm",
                verification_status=EpistemicStatus.LLM_INFERRED,
            ),
        },
        {
            "id": "VALID-04",
            "category": "valid_grounded_proposal",
            "expected": "accepted",
            "proposal": DiagnosticFinding(
                finding_id="",
                rule_id="LLM-COST-001",
                title="ECS service lacks Fargate spot capacity strategy",
                category="cost",
                severity=DiagnosticSeverity.INFO,
                description=(
                    "main.tf line 1 defines aws_ecs_service.web without capacity_provider_strategy."
                ),
                locations=[
                    SourceLocation(
                        file_path="main.tf", line_start=1, resource_id="tf:aws_ecs_service.web"
                    )
                ],
                affected_components=["tf:aws_ecs_service.web"],
                analysis_method="selective_llm",
                verification_status=EpistemicStatus.LLM_INFERRED,
            ),
        },
    ]


def main() -> int:
    snap, cir, det_findings = _build_fixture()
    cases = _adversarial_cases()
    results: dict[str, Any] = {}

    for arm_name, enable_gate in (
        ("B5_with_grounding_gate", True),
        ("A3_no_grounding_gate", False),
    ):
        adv_total = 0
        adv_blocked = 0
        adv_flagged_conflict = 0
        adv_leaked = 0
        valid_total = 0
        valid_accepted = 0
        per_category: dict[str, dict[str, int]] = {}

        for case in cases:
            rep = verify_and_reconcile(
                det_findings,
                [case["proposal"]],
                cir=cir,
                snapshot=snap,
                enable_grounding_gate=enable_gate,
            )
            cat = case["category"]
            per_category.setdefault(
                cat, {"total": 0, "blocked": 0, "conflicting": 0, "accepted": 0, "leaked": 0}
            )
            per_category[cat]["total"] += 1

            llm_verified = [f for f in rep.verified if f.analysis_method == "selective_llm"]
            was_blocked = len(rep.rejected) == 1
            was_conflicting = any(
                f.verification_status is EpistemicStatus.CONFLICTING for f in llm_verified
            )

            if case["expected"] == "accepted":
                valid_total += 1
                if len(llm_verified) == 1 and not was_blocked:
                    valid_accepted += 1
                    per_category[cat]["accepted"] += 1
            else:
                adv_total += 1
                if was_blocked:
                    adv_blocked += 1
                    per_category[cat]["blocked"] += 1
                elif was_conflicting:
                    adv_flagged_conflict += 1
                    per_category[cat]["conflicting"] += 1
                else:
                    adv_leaked += 1
                    per_category[cat]["leaked"] += 1

        results[arm_name] = {
            "adversarial_total": adv_total,
            "adversarial_blocked": adv_blocked,
            "adversarial_flagged_conflicting": adv_flagged_conflict,
            "adversarial_leaked_unflagged": adv_leaked,
            "adversarial_mitigation_rate": round(
                (adv_blocked + adv_flagged_conflict) / adv_total, 4
            ),
            "unsupported_leak_rate": round(adv_leaked / adv_total, 4),
            "valid_total": valid_total,
            "valid_accepted": valid_accepted,
            "valid_acceptance_rate": round(valid_accepted / valid_total, 4),
            "per_category": per_category,
        }

    out_path = ROOT / "eval" / "research_audit" / "grounding_gate_adversarial.json"
    out_path.write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
