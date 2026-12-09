"""Experimental baseline and ablation arms B1..B5 and A1..A5 (Phases 7 & 10)."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from cloudpilot_ai.analysis.agent import analyze_repository_with_trace
from cloudpilot_ai.analysis.policy import PolicyMode, PolicyParams
from cloudpilot_ai.analysis.snapshot import take_snapshot
from cloudpilot_ai.contracts import AnalysisRequest, RepositoryRef
from cloudpilot_ai.errors import AgentError, Budget
from cloudpilot_ai.intelligence import ArtifactCache
from cloudpilot_ai.models.findings import DiagnosticFinding, DiagnosticSeverity, SourceLocation
from cloudpilot_ai.ontology import EpistemicStatus, benchmark_type_of_detected_service
from cloudpilot_ai.pipelines import run_comprehensive_analysis
from cloudpilot_ai.ports import LLMGateway, RepositoryGateway
from cloudpilot_ai.trace import RunScope
from cloudpilot_ai.verification import verify_and_reconcile

ArmName = Literal[
    "B1_deterministic_only",
    "B2_single_llm",
    "B3_det_plus_single_llm",
    "B4_fixed_multi_agent",
    "B5_proposed_conditional_graph",
    "A1_no_deterministic_preproc",
    "A2_no_selective_routing",
    "A3_no_grounding_gate",
    "A4_no_specialist_decomp",
    "A5_no_cir_context",
]


class _SingleLLMFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rule_id: str = Field(max_length=64)
    title: str = Field(max_length=200)
    file_path: str = Field(max_length=512)
    severity: Literal["BLOCKER", "HIGH", "WARNING", "INFO"] = "WARNING"


class _SingleLLMResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    service_type: str | None = None
    port: int | None = Field(default=None, ge=1, le=65535)
    findings: list[_SingleLLMFinding] = Field(default_factory=list, max_length=20)


@dataclass
class ArmOutcome:
    arm: str
    predicted_service_type: str | None
    predicted_port: int | None
    abstained: bool
    rule_ids: list[str]
    findings: list[DiagnosticFinding]
    unverified_count: int
    evidence_valid_rate: float | None
    llm_calls: int
    input_tokens: int
    output_tokens: int
    cost_usd: float | None
    latency_ms: int
    errors: list[str] = field(default_factory=list)


def _extract_primary(outcome_report: Any) -> tuple[str | None, int | None]:
    if not outcome_report.services:
        return None, None
    svc = outcome_report.services[0].model_dump(mode="json")
    return benchmark_type_of_detected_service(svc), svc.get("port")


def run_arm(
    arm: ArmName,
    *,
    repo_name: str,
    commit_sha: str,
    repository: RepositoryGateway,
    llm: LLMGateway | None,
    cache: ArtifactCache | None = None,
) -> ArmOutcome:
    """Execute one controlled experimental arm on a single repository snapshot."""
    started = time.monotonic()
    req = AnalysisRequest(
        job_id=uuid.uuid4(),
        correlation_id=f"arm-{arm}",
        repository=RepositoryRef(
            owner="bench", name=repo_name, branch="main", commit_sha=commit_sha
        ),
        github_installation_ref="bench",
    )

    if arm in {"B1_deterministic_only", "B3_det_plus_single_llm", "A4_no_specialist_decomp"}:
        policy = (
            PolicyParams.deterministic_only() if arm == "B1_deterministic_only" else PolicyParams()
        )
        out = run_comprehensive_analysis(
            req,
            repository=repository,
            llm=None if arm == "B1_deterministic_only" else llm,
            policy=policy,
            cache=cache,
            enable_grounding_gate=True,
        )
        st, pt = _extract_primary(out.report)
        u_fn = (
            getattr(llm, "usage", None)
            if (llm is not None and arm != "B1_deterministic_only")
            else None
        )
        u = u_fn() if callable(u_fn) else None
        ev_valid = (
            1.0 if out.comprehensive.findings or not out.comprehensive.unverified_findings else 0.0
        )
        return ArmOutcome(
            arm=arm,
            predicted_service_type=st,
            predicted_port=pt,
            abstained=bool(out.report.missing_info),
            rule_ids=sorted({f.rule_id for f in out.comprehensive.findings}),
            findings=out.comprehensive.findings,
            unverified_count=len(out.comprehensive.unverified_findings),
            evidence_valid_rate=ev_valid,
            llm_calls=u.calls if u else 0,
            input_tokens=u.input_tokens if u else 0,
            output_tokens=u.output_tokens if u else 0,
            cost_usd=u.cost_usd if u else 0.0,
            latency_ms=int((time.monotonic() - started) * 1000),
            errors=out.partial_errors,
        )

    if arm in {"B2_single_llm", "A1_no_deterministic_preproc", "A5_no_cir_context"}:
        snap = take_snapshot(
            repository, budget=Budget(seconds=30), max_files=20, max_total_bytes=200_000
        )
        excerpts = "\n".join(f"FILE {p}:\n{t[:1200]}" for p, t in sorted(snap.files.items())[:8])[
            :10_000
        ]
        proposals: list[DiagnosticFinding] = []
        st, pt = None, None
        errs: list[str] = []
        if llm is not None and llm.available:
            try:
                resp = llm.complete_json(
                    task="single_llm_diagnostic",
                    system="Inspect repository files and list deployment defects as JSON.",
                    user=excerpts,
                    schema=_SingleLLMResponse,
                )
                if isinstance(resp.data, _SingleLLMResponse):
                    st = resp.data.service_type
                    pt = resp.data.port
                    for item in resp.data.findings:
                        proposals.append(
                            DiagnosticFinding(
                                finding_id=f"{item.rule_id}-{len(proposals)}",
                                rule_id=item.rule_id,
                                title=item.title,
                                category="configuration",
                                severity=DiagnosticSeverity(item.severity),
                                description=item.title,
                                locations=[SourceLocation(file_path=item.file_path)],
                                analysis_method="selective_llm",
                                verification_status=EpistemicStatus.LLM_INFERRED,
                            )
                        )
            except AgentError as exc:
                errs.append(exc.info.code.value)
        # B2 & A1 skip GroundingGate; A5 checks grounding against raw files
        known = set(snap.files)
        valid_count = sum(
            1 for p in proposals if all(loc.file_path in known for loc in p.locations)
        )
        ev_rate = (valid_count / len(proposals)) if proposals else None
        u_fn2 = getattr(llm, "usage", None) if llm is not None else None
        u = u_fn2() if callable(u_fn2) else None
        return ArmOutcome(
            arm=arm,
            predicted_service_type=st,
            predicted_port=pt,
            abstained=st is None and pt is None,
            rule_ids=sorted({f.rule_id for f in proposals}),
            findings=proposals,
            unverified_count=len(proposals) - valid_count,
            evidence_valid_rate=ev_rate,
            llm_calls=u.calls if u else 0,
            input_tokens=u.input_tokens if u else 0,
            output_tokens=u.output_tokens if u else 0,
            cost_usd=u.cost_usd if u else 0.0,
            latency_ms=int((time.monotonic() - started) * 1000),
            errors=errs,
        )

    # B4_fixed_multi_agent, A2_no_selective_routing, A3_no_grounding_gate, B5_proposed
    policy = (
        PolicyParams.always_llm()
        if arm in {"B4_fixed_multi_agent", "A2_no_selective_routing"}
        else PolicyParams()
    )
    out = run_comprehensive_analysis(
        req,
        repository=repository,
        llm=llm,
        policy=policy,
        cache=cache,
        enable_grounding_gate=(arm != "A3_no_grounding_gate"),
        enable_remediation_advisor=(arm == "B4_fixed_multi_agent"),
    )
    st, pt = _extract_primary(out.report)
    u_fn3 = getattr(llm, "usage", None) if llm is not None else None
    u = u_fn3() if callable(u_fn3) else None
    total_f = len(out.comprehensive.findings) + len(out.comprehensive.unverified_findings)
    ev_rate = (len(out.comprehensive.findings) / total_f) if total_f else 1.0
    return ArmOutcome(
        arm=arm,
        predicted_service_type=st,
        predicted_port=pt,
        abstained=bool(out.report.missing_info),
        rule_ids=sorted({f.rule_id for f in out.comprehensive.findings}),
        findings=out.comprehensive.findings,
        unverified_count=len(out.comprehensive.unverified_findings),
        evidence_valid_rate=ev_rate,
        llm_calls=u.calls if u else 0,
        input_tokens=u.input_tokens if u else 0,
        output_tokens=u.output_tokens if u else 0,
        cost_usd=u.cost_usd if u else 0.0,
        latency_ms=int((time.monotonic() - started) * 1000),
        errors=out.partial_errors,
    )


# Keep unused symbols referenced cleanly if needed by callers
_ = (analyze_repository_with_trace, PolicyMode, RunScope, verify_and_reconcile)
