"""Anti-hallucination guardrails for Phase 2-4 ArchitecturePlan, Policy citations, and IaC."""

from __future__ import annotations

import re

from pydantic import Field

from cloudpilot_ai.aws.policy_rag import VALID_POLICY_IDS
from cloudpilot_ai.contracts import ArchitecturePlan, Strict
from cloudpilot_ai.deployment.cfn_generator import DeploymentArtifact

_CITATION_RE = re.compile(r"\[([A-Z]{2,10}-[A-Z0-9]{2,10}-\d{2})\]")
_SECRET_LEAK_RE = re.compile(
    r"(?:AKIA[0-9A-Z]{16}|gsk_[A-Za-z0-9]{20,}|"
    r"MasterUserPassword:\s*['\"]?[A-Za-z0-9_@#$%^&*!]{6,}['\"]?)"
)


class GuardrailReport(Strict):
    """Deterministic verification result ensuring Phase 2-4 outputs are unhallucinated & safe."""

    passed: bool
    violations: list[str] = Field(default_factory=list)
    verified_policy_citations: list[str] = Field(default_factory=list)


def verify_architecture_guardrails(
    plan: ArchitecturePlan,
    *,
    artifact: DeploymentArtifact | None = None,
) -> GuardrailReport:
    """Check graph integrity, cost math, policy citation grounding, and IaC secret hygiene."""
    violations: list[str] = []
    known_ids = {c.id for c in plan.components}

    for comp in plan.components:
        for dep in comp.depends_on:
            if dep not in known_ids:
                violations.append(f"Hallucinated dependency '{dep}' on component '{comp.id}'.")

    for line in plan.cost.lines:
        if line.component_id not in known_ids:
            violations.append(f"CostLine references unknown component '{line.component_id}'.")

    if abs(sum(line.monthly_usd for line in plan.cost.lines) - plan.cost.monthly_total) > 0.01:
        violations.append("CostEstimate monthly_total does not equal sum of CostLines.")

    verified_citations: list[str] = []
    for assumption in plan.assumptions:
        for cid in _CITATION_RE.findall(assumption.statement):
            if cid not in VALID_POLICY_IDS:
                violations.append(f"Hallucinated policy citation '[{cid}]' in assumption.")
            elif cid not in verified_citations:
                verified_citations.append(cid)

    if artifact is not None:
        if not artifact.validation.valid:
            violations.append(
                f"Generated {artifact.format} artifact failed structural/lint validation."
            )
        if _SECRET_LEAK_RE.search(artifact.template_yaml):
            violations.append("Generated IaC artifact contains a hardcoded secret pattern.")

    return GuardrailReport(
        passed=not violations,
        violations=violations,
        verified_policy_citations=verified_citations,
    )
