"""Phase 7 Conditional Diagnostic LangGraph Orchestrator with partial-result preservation."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from cloudpilot_ai.agents import (
    RemediationOutput,
    run_cross_layer_synthesizer,
    run_remediation_advisor,
)
from cloudpilot_ai.analysis.agent import MAX_BYTES_READ, MAX_FILES_READ
from cloudpilot_ai.analysis.ambiguity import resolve_with_llm_detailed
from cloudpilot_ai.analysis.assemble import assemble
from cloudpilot_ai.analysis.detect_infra import (
    detect_code_signals,
    detect_compose,
    detect_compose_hosts,
    detect_config_files,
    detect_dockerfiles,
    detect_env,
    detect_files_outside_the_commit,
    detect_k8s_images,
    detect_static,
)
from cloudpilot_ai.analysis.detect_lang import (
    detect_go,
    detect_jvm,
    detect_node,
    detect_other,
    detect_python,
)
from cloudpilot_ai.analysis.facts import Facts
from cloudpilot_ai.analysis.policy import PolicyMode, PolicyParams, plan_resolution
from cloudpilot_ai.analysis.secrets import detect_secrets
from cloudpilot_ai.analysis.snapshot import Snapshot
from cloudpilot_ai.contracts import AnalysisReport, AnalysisRequest, Stage
from cloudpilot_ai.errors import AgentError, Budget
from cloudpilot_ai.intelligence import ArtifactCache, take_scoped_snapshot
from cloudpilot_ai.models.cir import CloudPilotIR, RepositoryInventory
from cloudpilot_ai.models.communication import CommunicationMatrix
from cloudpilot_ai.models.findings import ComprehensiveReport, DiagnosticFinding
from cloudpilot_ai.models.graphs import ArchitectureGraphs
from cloudpilot_ai.ports import LLMGateway, RepositoryGateway
from cloudpilot_ai.rules import DeterministicBundle, run_deterministic_engine
from cloudpilot_ai.verification import VerificationReport, verify_and_reconcile


@dataclass
class ComprehensiveOutcome:
    report: AnalysisReport
    comprehensive: ComprehensiveReport
    cir: CloudPilotIR
    graphs: ArchitectureGraphs
    matrix: CommunicationMatrix
    verification: VerificationReport
    remediation: RemediationOutput | None = None
    partial_errors: list[str] = field(default_factory=list)


class DiagnosticState(TypedDict, total=False):
    request: AnalysisRequest
    snapshot: Snapshot
    facts: Facts
    bundle: DeterministicBundle
    llm_proposals: list[DiagnosticFinding]
    verification: VerificationReport
    remediation: RemediationOutput | None
    partial_errors: list[str]
    model_used: str | None
    started: float


def build_diagnostic_graph(
    *,
    repository: RepositoryGateway,
    llm: LLMGateway | None,
    budget: Budget,
    policy: PolicyParams,
    cache: ArtifactCache | None = None,
    enable_grounding_gate: bool = True,
    enable_remediation_advisor: bool = False,
    enable_cir: bool = True,
) -> Any:
    """Build the conditional LangGraph execution graph for comprehensive analysis."""

    def ingest_and_detect(state: DiagnosticState) -> DiagnosticState:
        req = state["request"]
        budget.check(Stage.FETCH_REPOSITORY)
        snap = take_scoped_snapshot(
            repository,
            budget=budget,
            max_files=min(req.limits_max_files, MAX_FILES_READ),
            max_total_bytes=min(req.limits_max_bytes, MAX_BYTES_READ),
            sub_path=req.sub_path,
        )
        facts = Facts(snapshot=snap, repo_name=req.repository.name)
        budget.check(Stage.ANALYZE)
        for det in (detect_python, detect_node, detect_jvm, detect_go, detect_other):
            det(facts)
        detect_dockerfiles(facts)
        detect_compose(facts)
        detect_k8s_images(facts)
        detect_static(facts)
        detect_config_files(facts)
        detect_files_outside_the_commit(facts)
        detect_env(facts)
        detect_code_signals(facts)
        detect_compose_hosts(facts)
        detect_secrets(facts)
        return {"snapshot": snap, "facts": facts, "partial_errors": []}

    def build_cir_and_rules(state: DiagnosticState) -> DiagnosticState:
        budget.check(Stage.ANALYZE)
        req = state["request"]
        if not enable_cir:
            return {
                "bundle": DeterministicBundle(
                    cir=CloudPilotIR(
                        repo_name=req.repository.name,
                        sub_path=req.sub_path,
                        inventory=RepositoryInventory(
                            total_listed=0, total_read=0, total_ignored=0
                        ),
                    ),
                    graphs=ArchitectureGraphs(),
                    matrix=CommunicationMatrix(),
                    findings=[],
                ),
                "llm_proposals": [],
            }
        bundle = run_deterministic_engine(
            state["snapshot"], state["facts"], sub_path=req.sub_path, cache=cache
        )
        return {"bundle": bundle, "llm_proposals": []}

    def route_uncertainty(state: DiagnosticState) -> str:
        if llm is None or not llm.available or policy.mode is PolicyMode.DETERMINISTIC_ONLY:
            return "verify"
        facts = state["facts"]
        plan = plan_resolution(facts, policy)
        facts.policy_decisions = [d.as_dict() for d in plan.decisions]
        facts.escalations.update(plan.user_roots)
        if plan.will_call_llm or state["bundle"].cir.unresolved_indirections:
            return "specialists"
        return "verify"

    def run_specialists(state: DiagnosticState) -> DiagnosticState:
        assert llm is not None  # noqa: S101 - guarded by route_uncertainty
        facts = state["facts"]
        snap = state["snapshot"]
        bundle = state["bundle"]
        errors = list(state.get("partial_errors") or [])
        proposals: list[DiagnosticFinding] = []
        model_used: str | None = None

        plan = plan_resolution(facts, policy)
        if plan.will_call_llm:
            try:
                budget.check(Stage.ANALYZE)
                res = resolve_with_llm_detailed(
                    facts,
                    llm,
                    [facts.services[r] for r in plan.llm_roots],
                    apply_rule=policy.apply_rule,
                )
                model_used = res.model
                if res.failure_code:
                    errors.append(f"ambiguity_resolver:{res.failure_code}")
            except AgentError as exc:
                errors.append(f"ambiguity_resolver:{exc.info.code.value}")

        if bundle.cir.unresolved_indirections:
            try:
                budget.check(Stage.ANALYZE)
                synth_findings, synth_err = run_cross_layer_synthesizer(bundle.cir, snap, llm)
                proposals.extend(synth_findings)
                if synth_err:
                    errors.append(f"cross_layer_synthesizer:{synth_err}")
            except AgentError as exc:
                errors.append(f"cross_layer_synthesizer:{exc.info.code.value}")

        return {
            "llm_proposals": proposals,
            "partial_errors": errors,
            "model_used": model_used,
        }

    def verify_findings(state: DiagnosticState) -> DiagnosticState:
        bundle = state["bundle"]
        ver = verify_and_reconcile(
            bundle.findings,
            state.get("llm_proposals") or [],
            cir=bundle.cir,
            snapshot=state["snapshot"],
            enable_grounding_gate=enable_grounding_gate,
        )
        return {"verification": ver}

    def route_remediation(state: DiagnosticState) -> str:
        if (
            enable_remediation_advisor
            and llm is not None
            and llm.available
            and state["verification"].verified
        ):
            return "advise"
        return "done"

    def advise_remediation(state: DiagnosticState) -> DiagnosticState:
        assert llm is not None  # noqa: S101
        errors = list(state.get("partial_errors") or [])
        rem, err = run_remediation_advisor(state["verification"].verified, llm)
        if err:
            errors.append(f"remediation_advisor:{err}")
        return {"remediation": rem, "partial_errors": errors}

    g = StateGraph(DiagnosticState)
    g.add_node("ingest_and_detect", ingest_and_detect)
    g.add_node("build_cir_and_rules", build_cir_and_rules)
    g.add_node("run_specialists", run_specialists)
    g.add_node("verify_findings", verify_findings)
    g.add_node("advise_remediation", advise_remediation)

    g.add_edge(START, "ingest_and_detect")
    g.add_edge("ingest_and_detect", "build_cir_and_rules")
    g.add_conditional_edges(
        "build_cir_and_rules",
        route_uncertainty,
        {"specialists": "run_specialists", "verify": "verify_findings"},
    )
    g.add_edge("run_specialists", "verify_findings")
    g.add_conditional_edges(
        "verify_findings",
        route_remediation,
        {"advise": "advise_remediation", "done": END},
    )
    g.add_edge("advise_remediation", END)
    return g.compile()


def run_comprehensive_analysis(
    request: AnalysisRequest,
    *,
    repository: RepositoryGateway,
    llm: LLMGateway | None = None,
    budget: Budget | None = None,
    policy: PolicyParams | None = None,
    cache: ArtifactCache | None = None,
    enable_grounding_gate: bool = True,
    enable_remediation_advisor: bool = False,
    enable_cir: bool = True,
) -> ComprehensiveOutcome:
    """Execute the full conditional LangGraph diagnostic pipeline."""
    started = time.monotonic()
    b = budget or Budget(seconds=120)
    p = policy or PolicyParams()
    graph = build_diagnostic_graph(
        repository=repository,
        llm=llm,
        budget=b,
        policy=p,
        cache=cache,
        enable_grounding_gate=enable_grounding_gate,
        enable_remediation_advisor=enable_remediation_advisor,
        enable_cir=enable_cir,
    )
    final: DiagnosticState = graph.invoke({"request": request, "started": started})
    facts = final["facts"]
    bundle = final["bundle"]
    ver = final["verification"]
    duration_ms = int((time.monotonic() - started) * 1000)

    report = assemble(
        facts,
        repository=request.repository,
        answers=request.user_answers,
        duration_ms=duration_ms,
        model=final.get("model_used"),
    )
    comp = ComprehensiveReport(
        findings=ver.verified,
        unverified_findings=ver.rejected,
        telemetry={
            "duration_ms": duration_ms,
            "duplicates_removed": ver.duplicates_removed,
            "conflicts_detected": ver.conflicts_detected,
            "partial_errors": final.get("partial_errors") or [],
            "cache_hits": cache.stats.hits if cache else 0,
            "cache_misses": cache.stats.misses if cache else 0,
        },
    )
    return ComprehensiveOutcome(
        report=report,
        comprehensive=comp,
        cir=bundle.cir,
        graphs=bundle.graphs,
        matrix=bundle.matrix,
        verification=ver,
        remediation=final.get("remediation"),
        partial_errors=list(final.get("partial_errors") or []),
    )
