"""Controlled baseline and ablation evaluation harness (isolated from production defaults).

WARNING: Arms marked `unsafe_eval_only=True` intentionally disable specific CloudPilot safeguards
(e.g., GroundingGate, CIR context, policy guardrails, deployment binding) strictly for academic
ablation measurement. They must NEVER be used in production code paths.
"""

from __future__ import annotations

import time
from typing import Literal

from pydantic import Field

from cloudpilot_ai.evaluation.schemas import (
    CostLatencyRecord,
    FailureCategory,
    StrictEvalModel,
)

AblationArmName = Literal[
    "full_cloudpilot",
    "reference_iac_baseline",
    "simple_llm_baseline",
    "deterministic_only",
    "always_invoke_llm",
    "bm25_only_rag",
    "vector_only_rag",
    "hybrid_rag",
    "no_cir_UNSAFE_EVAL_ONLY",
    "no_grounding_gate_UNSAFE_EVAL_ONLY",
    "no_deterministic_rules_UNSAFE_EVAL_ONLY",
    "no_policy_guardrails_UNSAFE_EVAL_ONLY",
    "no_deployment_binding_UNSAFE_EVAL_ONLY",
]


class AblationConfig(StrictEvalModel):
    """Unified experimental configuration ensuring identical repos, prompts, budget, and model."""

    arm: AblationArmName
    unsafe_eval_only: bool = False
    cir_enabled: bool = True
    grounding_gate_enabled: bool = True
    deterministic_rules_enabled: bool = True
    selective_llm_enabled: bool = True
    retrieval_mode: Literal["bm25", "vector", "hybrid"] = "hybrid"
    policy_guardrails_enabled: bool = True
    deployment_binding_enabled: bool = True
    llm_provider: str = "deterministic"
    llm_model: str = "none"
    prompt_version: str = "v1"
    temperature: float = 0.0
    budget_usd: float = Field(default=5.0, ge=0.0)


class AblationMetrics(StrictEvalModel):
    arm: AblationArmName
    unsafe_eval_only: bool
    sample_size: int = Field(ge=0)
    accuracy: float = Field(ge=0.0, le=1.0)
    precision: float = Field(ge=0.0, le=1.0)
    recall: float = Field(ge=0.0, le=1.0)
    f1: float = Field(ge=0.0, le=1.0)
    unsupported_claim_rate: float = Field(ge=0.0, le=1.0)
    citation_precision: float = Field(ge=0.0, le=1.0)
    artifact_valid_rate: float = Field(ge=0.0, le=1.0)
    deployment_success_rate: float | None = Field(default=None, ge=0.0, le=1.0)
    cost_latency: CostLatencyRecord
    failure_categories: list[FailureCategory] = Field(default_factory=list)


class RepoEvalObservation(StrictEvalModel):
    """Per-repository ground-truth vs prediction observation for scoring an ablation arm."""

    repository: str
    true_positives: int = Field(ge=0)
    false_positives: int = Field(ge=0)
    false_negatives: int = Field(ge=0)
    exact_match: bool
    total_claims: int = Field(default=0, ge=0)
    unsupported_claims: int = Field(default=0, ge=0)
    total_citations: int = Field(default=0, ge=0)
    verified_citations: int = Field(default=0, ge=0)
    artifact_valid: bool = True
    deployment_success: bool | None = None
    llm_calls: int = Field(default=0, ge=0)
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    latency_ms: float = Field(default=0.0, ge=0.0)
    estimated_cost_usd: float = Field(default=0.0, ge=0.0)
    failure_category: FailureCategory | None = None


def standard_ablation_matrix(
    *,
    llm_provider: str = "deterministic",
    llm_model: str = "none",
    prompt_version: str = "v1",
    budget_usd: float = 5.0,
) -> list[AblationConfig]:
    """Return the complete, controlled baseline & ablation arm matrix with shared settings."""
    shared = {
        "llm_provider": llm_provider,
        "llm_model": llm_model,
        "prompt_version": prompt_version,
        "budget_usd": budget_usd,
    }
    return [
        AblationConfig(arm="full_cloudpilot", **shared),
        AblationConfig(arm="reference_iac_baseline", **shared),
        AblationConfig(
            arm="simple_llm_baseline",
            unsafe_eval_only=True,
            cir_enabled=False,
            grounding_gate_enabled=False,
            deterministic_rules_enabled=False,
            selective_llm_enabled=False,
            policy_guardrails_enabled=False,
            deployment_binding_enabled=False,
            **shared,
        ),
        AblationConfig(arm="deterministic_only", selective_llm_enabled=False, **shared),
        AblationConfig(arm="always_invoke_llm", selective_llm_enabled=False, **shared),
        AblationConfig(arm="bm25_only_rag", retrieval_mode="bm25", **shared),
        AblationConfig(arm="vector_only_rag", retrieval_mode="vector", **shared),
        AblationConfig(arm="hybrid_rag", retrieval_mode="hybrid", **shared),
        AblationConfig(
            arm="no_cir_UNSAFE_EVAL_ONLY",
            unsafe_eval_only=True,
            cir_enabled=False,
            **shared,
        ),
        AblationConfig(
            arm="no_grounding_gate_UNSAFE_EVAL_ONLY",
            unsafe_eval_only=True,
            grounding_gate_enabled=False,
            **shared,
        ),
        AblationConfig(
            arm="no_deterministic_rules_UNSAFE_EVAL_ONLY",
            unsafe_eval_only=True,
            deterministic_rules_enabled=False,
            **shared,
        ),
        AblationConfig(
            arm="no_policy_guardrails_UNSAFE_EVAL_ONLY",
            unsafe_eval_only=True,
            policy_guardrails_enabled=False,
            **shared,
        ),
        AblationConfig(
            arm="no_deployment_binding_UNSAFE_EVAL_ONLY",
            unsafe_eval_only=True,
            deployment_binding_enabled=False,
            **shared,
        ),
    ]


def score_ablation_arm(
    config: AblationConfig,
    observations: list[RepoEvalObservation],
) -> AblationMetrics:
    """Aggregate precision/recall/F1, grounding, artifact validity, cost, and latency."""
    started = time.monotonic()
    n = len(observations)
    if n == 0:
        raise ValueError("Cannot score an ablation arm with zero observations.")

    tp = sum(o.true_positives for o in observations)
    fp = sum(o.false_positives for o in observations)
    fn = sum(o.false_negatives for o in observations)
    precision = tp / (tp + fp) if (tp + fp) > 0 else 1.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 1.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    accuracy = sum(1 for o in observations if o.exact_match) / n

    total_claims = sum(o.total_claims for o in observations)
    unsupported = sum(o.unsupported_claims for o in observations)
    unsupported_rate = unsupported / total_claims if total_claims > 0 else 0.0

    total_cites = sum(o.total_citations for o in observations)
    verified_cites = sum(o.verified_citations for o in observations)
    cite_prec = verified_cites / total_cites if total_cites > 0 else 1.0

    artifact_rate = sum(1 for o in observations if o.artifact_valid) / n
    dep_obs = [o.deployment_success for o in observations if o.deployment_success is not None]
    dep_rate = (sum(1 for d in dep_obs if d) / len(dep_obs)) if dep_obs else None

    failures = [o.failure_category for o in observations if o.failure_category is not None]
    elapsed_ms = (time.monotonic() - started) * 1000.0
    wall_ms = sum(o.latency_ms for o in observations) or elapsed_ms

    return AblationMetrics(
        arm=config.arm,
        unsafe_eval_only=config.unsafe_eval_only,
        sample_size=n,
        accuracy=round(accuracy, 4),
        precision=round(precision, 4),
        recall=round(recall, 4),
        f1=round(f1, 4),
        unsupported_claim_rate=round(unsupported_rate, 4),
        citation_precision=round(cite_prec, 4),
        artifact_valid_rate=round(artifact_rate, 4),
        deployment_success_rate=round(dep_rate, 4) if dep_rate is not None else None,
        cost_latency=CostLatencyRecord(
            llm_provider=config.llm_provider,
            llm_model=config.llm_model,
            llm_calls=sum(o.llm_calls for o in observations),
            prompt_tokens=sum(o.prompt_tokens for o in observations),
            completion_tokens=sum(o.completion_tokens for o in observations),
            wall_clock_latency_ms=round(wall_ms, 2),
            estimated_api_cost_usd=round(sum(o.estimated_cost_usd for o in observations), 6),
        ),
        failure_categories=failures,
    )
