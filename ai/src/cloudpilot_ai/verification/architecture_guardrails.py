"""Anti-hallucination guardrails for Phase 2-4 ArchitecturePlan, Policy citations, and IaC."""

from __future__ import annotations

import re

from pydantic import Field

from cloudpilot_ai.aws.vector_rag import FULL_VALID_POLICY_IDS
from cloudpilot_ai.contracts import ArchitecturePlan, Component, Strict
from cloudpilot_ai.deployment.cfn_generator import DeploymentArtifact

_CITATION_RE = re.compile(r"\[([A-Z]{2,10}-[A-Z0-9]{2,10}-\d{2})\]")
_REGION_RE = re.compile(r"^[a-z]{2}-[a-z]+-\d$")
_SECRET_LEAK_RE = re.compile(
    r"(?:AKIA[0-9A-Z]{16}|"
    r"gsk_[A-Za-z0-9]{20,}|"
    r"sk-[A-Za-z0-9_-]{20,}|"
    r"ghp_[A-Za-z0-9]{20,}|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    r"MasterUserPassword:\s*['\"]?[A-Za-z0-9_@#$%^&*!]{6,}['\"]?)"
)


class GuardrailReport(Strict):
    """Deterministic verification result ensuring Phase 2-4 outputs are unhallucinated & safe."""

    passed: bool
    violations: list[str] = Field(default_factory=list)
    verified_policy_citations: list[str] = Field(default_factory=list)


def _find_dependency_cycle(components: list[Component]) -> list[str] | None:
    adj = {c.id: list(c.depends_on) for c in components}
    state: dict[str, int] = {}  # 0=unvisited, 1=visiting, 2=done
    path: list[str] = []

    def dfs(node: str) -> list[str] | None:
        state[node] = 1
        path.append(node)
        for nxt in adj.get(node, ()):
            if nxt not in adj:
                continue
            if state.get(nxt, 0) == 1:
                idx = path.index(nxt)
                return [*path[idx:], nxt]
            if state.get(nxt, 0) == 0:
                cyc = dfs(nxt)
                if cyc is not None:
                    return cyc
        path.pop()
        state[node] = 2
        return None

    for cid in adj:
        if state.get(cid, 0) == 0:
            cyc = dfs(cid)
            if cyc is not None:
                return cyc
    return None


def verify_architecture_guardrails(
    plan: ArchitecturePlan,
    *,
    artifact: DeploymentArtifact | None = None,
    retrieved_policy_ids: set[str] | frozenset[str] | None = None,
) -> GuardrailReport:
    """Verify DAG integrity, region, cost math, policy citation grounding, and secret safety."""
    violations: list[str] = []
    known_ids = {c.id for c in plan.components}
    allowed_policies = (
        frozenset(retrieved_policy_ids) & FULL_VALID_POLICY_IDS
        if retrieved_policy_ids is not None
        else FULL_VALID_POLICY_IDS
    )

    if not _REGION_RE.match(plan.region):
        violations.append(f"Invalid AWS region format '{plan.region}'.")

    for comp in plan.components:
        for dep in comp.depends_on:
            if dep not in known_ids:
                violations.append(f"Hallucinated dependency '{dep}' on component '{comp.id}'.")
        for k, v in comp.config.items():
            if isinstance(v, str) and _SECRET_LEAK_RE.search(v):
                violations.append(
                    f"Component '{comp.id}' config '{k}' contains a hardcoded secret pattern."
                )

    cycle = _find_dependency_cycle(plan.components)
    if cycle is not None:
        violations.append(f"Circular component dependency detected: {' -> '.join(cycle)}.")

    seen_cost_ids: set[str] = set()
    for line in plan.cost.lines:
        if line.component_id not in known_ids:
            violations.append(f"CostLine references unknown component '{line.component_id}'.")
        if line.component_id in seen_cost_ids:
            violations.append(f"Duplicate CostLine for component '{line.component_id}'.")
        seen_cost_ids.add(line.component_id)
        if line.monthly_usd < 0:
            violations.append(
                f"Negative monthly_usd ({line.monthly_usd}) on '{line.component_id}'."
            )

    if abs(sum(line.monthly_usd for line in plan.cost.lines) - plan.cost.monthly_total) > 0.01:
        violations.append("CostEstimate monthly_total does not equal sum of CostLines.")

    verified_citations: list[str] = []

    def _check_citations(text: str, location: str) -> None:
        for cid in _CITATION_RE.findall(text):
            if cid not in FULL_VALID_POLICY_IDS:
                violations.append(f"Hallucinated policy citation '[{cid}]' in {location}.")
            elif cid not in allowed_policies:
                violations.append(
                    f"Unretrieved policy citation '[{cid}]' in {location} (not in RAG context)."
                )
            elif cid not in verified_citations:
                verified_citations.append(cid)

    for assumption in plan.assumptions:
        _check_citations(assumption.statement, "assumption")
    for comp in plan.components:
        _check_citations(comp.rationale, f"component '{comp.id}' rationale")
    for risk in plan.risks:
        _check_citations(risk.message, "risk")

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
