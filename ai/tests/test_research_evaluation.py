"""Deterministic unit tests for CloudPilot's research evaluation package and protocols."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from cloudpilot_ai.evaluation.ablations import (
    RepoEvalObservation,
    score_ablation_arm,
    standard_ablation_matrix,
)
from cloudpilot_ai.evaluation.adversarial import run_adversarial_suite
from cloudpilot_ai.evaluation.benchmark_integrity import (
    BenchmarkMetadata,
    audit_benchmark_integrity,
)
from cloudpilot_ai.evaluation.human_eval import (
    HumanEvaluationSession,
    HumanRatingItem,
    compute_cohens_kappa,
    compute_krippendorffs_alpha_ordinal,
    export_human_eval_csv,
    summarize_human_evaluation,
)
from cloudpilot_ai.evaluation.schemas import (
    AnnotationManifest,
    DeploymentEvaluationRecord,
    FailureCategory,
    FailureEvent,
    build_reproducibility_manifest,
    summarize_failures,
)
from cloudpilot_ai.evaluation.statistics import (
    ArmSample,
    analyze_selective_tradeoff,
    compare_paired_samples,
    holm_bonferroni_adjust,
    mcnemar_exact_p,
    sensitivity_analysis,
    stratify_metric,
    summarize_metric,
)

ROOT = Path(__file__).resolve().parents[2]
PROTOCOL_DIR = ROOT / "ai" / "eval" / "research_protocol"


def test_deployment_evaluation_record_enforces_formal_success_definition() -> None:
    ok = DeploymentEvaluationRecord(
        repository="acme/api",
        commit_sha="a" * 40,
        environment="staging",
        artifact_valid=True,
        plan_valid=True,
        apply_success=True,
        service_reachable=True,
        health_success=True,
        smoke_test_success=True,
        drift_detected=False,
        deployment_success=True,
        cost_estimate_usd=36.5,
        latency_ms=4200.0,
    )
    assert ok.deployment_success is True

    # Cannot claim deployment_success=True if health_success is False or drift_detected is True
    with pytest.raises(ValueError, match="deployment_success=True requires"):
        DeploymentEvaluationRecord(
            repository="acme/api",
            commit_sha="a" * 40,
            artifact_valid=True,
            plan_valid=True,
            apply_success=True,
            service_reachable=True,
            health_success=False,
            smoke_test_success=True,
            drift_detected=False,
            deployment_success=True,
        )

    # Failed deployment must declare a FailureCategory
    with pytest.raises(ValueError, match="failure_category is required"):
        DeploymentEvaluationRecord(
            repository="acme/api",
            commit_sha="a" * 40,
            artifact_valid=True,
            plan_valid=False,
            apply_success=False,
            service_reachable=False,
            health_success=False,
            smoke_test_success=False,
            deployment_success=False,
        )


def test_reproducibility_manifest_hashes_and_blocks_secrets(tmp_path: Path) -> None:
    artifact = tmp_path / "summary.json"
    artifact.write_text('{"ok": true}\n', encoding="utf-8")
    manifest = build_reproducibility_manifest(
        source_branch="feat/hybrid-vectordb-rag",
        source_commit="e2d9047",
        repository_commit_shas={"acme/api": "b" * 40},
        benchmark_version="real_v4",
        policy_corpus_version="aws-waf-2026-12",
        aws_price_snapshot="aws-us-east-1-rate-evidence.json",
        output_artifacts={"summary": artifact},
    )
    assert len(manifest.config_hash) == 64
    assert len(manifest.output_artifact_hashes["summary"]) == 64

    # Secret-like key or token value must be rejected
    with pytest.raises(ValueError, match="Secret-like"):
        build_reproducibility_manifest(
            source_branch="feat/hybrid-vectordb-rag",
            source_commit="e2d9047",
            repository_commit_shas={},
            benchmark_version="real_v4",
            policy_corpus_version="aws-waf-2026-12",
            aws_price_snapshot="snap.json",
            decoding_settings={"api_key": "should-fail"},
        )
    with pytest.raises(ValueError, match="Secret-like"):
        build_reproducibility_manifest(
            source_branch="feat/hybrid-vectordb-rag",
            source_commit="e2d9047",
            repository_commit_shas={},
            benchmark_version="real_v4",
            policy_corpus_version="aws-waf-2026-12",
            aws_price_snapshot="AKIAIOSFODNN7EXAMPLE",
        )


def test_statistics_paired_comparison_sensitivity_and_selective_tradeoff() -> None:
    summary = summarize_metric([0.8, 0.85, 0.9, 0.95, 1.0])
    assert summary.n == 5
    assert summary.mean == pytest.approx(0.9)
    assert summary.median == pytest.approx(0.9)
    assert summary.ci_95_low is not None
    assert summary.ci_95_high is not None
    assert summary.small_sample_warning is not None

    comp = compare_paired_samples(
        [0.6, 0.65, 0.7, 0.72, 0.68, 0.66], [0.85, 0.88, 0.9, 0.92, 0.91, 0.89]
    )
    assert comp.mean_difference is not None
    assert comp.mean_difference > 0.15
    assert comp.cohens_d is not None
    assert comp.cohens_d > 1.0
    assert comp.sign_test_p_value == pytest.approx(0.03125)
    assert comp.significant_at_0_05 is True

    assert mcnemar_exact_p(0, 7) < 0.02
    holm = holm_bonferroni_adjust({"a": 0.001, "b": 0.04, "c": 0.5})
    assert holm["a"] == pytest.approx(0.003)
    assert holm["b"] == pytest.approx(0.08)
    assert holm["c"] == pytest.approx(0.5)

    sens = sensitivity_analysis([0.1, 0.85, 0.88, 0.90, 0.92, 1.0], drop_each_side=1)
    assert sens.n_full == 6
    assert sens.n_trimmed == 4
    assert sens.trimmed_mean is not None
    assert sens.full_mean is not None
    assert sens.trimmed_mean > sens.full_mean

    strat = stratify_metric(
        [("python", 0.9), ("python", 0.8), ("go", 1.0)],
        category_fn=lambda x: x[0],
        value_fn=lambda x: x[1],
    )
    assert set(strat) == {"go", "python"}
    assert strat["python"].n == 2

    det = [
        ArmSample(
            repository="r1", correct=True, llm_calls=0, tokens=0, latency_ms=20, cost_usd=0.0
        ),
        ArmSample(
            repository="r2", correct=False, llm_calls=0, tokens=0, latency_ms=25, cost_usd=0.0
        ),
    ]
    sel = [
        ArmSample(
            repository="r1", correct=True, llm_calls=0, tokens=0, latency_ms=20, cost_usd=0.0
        ),
        ArmSample(
            repository="r2",
            correct=True,
            ambiguous=True,
            llm_calls=1,
            tokens=1200,
            latency_ms=800,
            cost_usd=0.002,
        ),
    ]
    always = [
        ArmSample(
            repository="r1", correct=True, llm_calls=2, tokens=2400, latency_ms=1500, cost_usd=0.004
        ),
        ArmSample(
            repository="r2", correct=True, llm_calls=2, tokens=2400, latency_ms=1600, cost_usd=0.004
        ),
    ]
    trade = analyze_selective_tradeoff(det, sel, always)
    assert trade.llm_calls_avoided == 3
    assert trade.llm_call_reduction_pct == 75.0
    assert trade.token_reduction_pct == 75.0
    assert trade.accuracy_delta_vs_det == 0.5
    assert trade.deterministic_only_failures == ["r2"]
    assert len(trade.tradeoff_curve) == 3


def test_ablation_matrix_and_scoring() -> None:
    matrix = standard_ablation_matrix(llm_provider="deterministic", llm_model="none")
    arms = {cfg.arm for cfg in matrix}
    assert "full_cloudpilot" in arms
    assert "bm25_only_rag" in arms
    assert "vector_only_rag" in arms
    assert "hybrid_rag" in arms
    assert "no_grounding_gate_UNSAFE_EVAL_ONLY" in arms
    assert "no_cir_UNSAFE_EVAL_ONLY" in arms
    for cfg in matrix:
        if "UNSAFE_EVAL_ONLY" in cfg.arm:
            assert cfg.unsafe_eval_only is True

    scored = score_ablation_arm(
        matrix[0],
        [
            RepoEvalObservation(
                repository="r1",
                true_positives=4,
                false_positives=0,
                false_negatives=1,
                exact_match=True,
                total_claims=5,
                unsupported_claims=0,
                total_citations=3,
                verified_citations=3,
                artifact_valid=True,
                deployment_success=True,
                latency_ms=120.0,
            )
        ],
    )
    assert scored.precision == 1.0
    assert scored.recall == 0.8
    assert scored.unsupported_claim_rate == 0.0
    assert scored.citation_precision == 1.0


def test_adversarial_safety_suite_achieves_zero_false_negatives_and_zero_false_positives() -> None:
    summary = run_adversarial_suite()
    assert summary.adversarial_cases == 11
    assert summary.benign_controls == 2
    assert summary.detection_rate == 1.0
    assert summary.false_positive_rate == 0.0
    assert summary.false_negative_rate == 0.0
    assert summary.secret_leaks_prevented >= 1
    assert summary.fake_citations_rejected >= 1
    assert summary.unsafe_deployment_prevented >= 5


def test_human_evaluation_uncollected_status_and_agreement_math() -> None:
    empty_session = HumanEvaluationSession.model_validate_json(
        (PROTOCOL_DIR / "human_eval_protocol.json").read_text(encoding="utf-8")
    )
    empty_summary = summarize_human_evaluation(empty_session)
    assert empty_summary.status == "uncollected_no_participants"
    assert empty_summary.total_ratings == 0

    assert compute_cohens_kappa([True, True, False, False], [True, True, False, False]) == 1.0
    alpha = compute_krippendorffs_alpha_ordinal({"t1": [5, 5], "t2": [2, 2], "t3": [4, 4]})
    assert alpha == 1.0

    synthetic_session = HumanEvaluationSession(
        ratings=[
            HumanRatingItem(
                task_id="T1",
                repository_code="REPO_01",
                blinded_arm_code="ARM_A",
                rater_id="R1",
                experience_years=6,
                correctness=5,
                usefulness=4,
                clarity=5,
                trustworthiness=4,
                actionability=4,
                citation_quality=5,
                deployment_readiness=4,
                time_to_review_seconds=180.0,
                willing_to_approve=True,
            ),
            HumanRatingItem(
                task_id="T1",
                repository_code="REPO_01",
                blinded_arm_code="ARM_A",
                rater_id="R2",
                experience_years=5,
                correctness=5,
                usefulness=4,
                clarity=4,
                trustworthiness=4,
                actionability=4,
                citation_quality=5,
                deployment_readiness=4,
                time_to_review_seconds=210.0,
                willing_to_approve=True,
            ),
        ]
    )
    done = summarize_human_evaluation(synthetic_session)
    assert done.status == "completed"
    assert done.approval_rate == 1.0
    csv_text = export_human_eval_csv(synthetic_session)
    assert "blinded_arm_code" in csv_text
    assert "ARM_A" in csv_text


def test_benchmark_metadata_annotation_manifest_and_failure_fixtures_are_valid() -> None:
    meta = BenchmarkMetadata.model_validate_json(
        (PROTOCOL_DIR / "benchmark_metadata.json").read_text(encoding="utf-8")
    )
    report = audit_benchmark_integrity(
        meta,
        prompt_and_code_paths=list((ROOT / "ai" / "src" / "cloudpilot_ai").rglob("*.py")),
        policy_corpus_paths=list((ROOT / "ai" / "src" / "cloudpilot_ai" / "aws").rglob("*.json")),
    )
    assert report.valid is True
    assert report.repository_count == 20
    assert report.missing_generalization_categories == []

    ann = AnnotationManifest.model_validate_json(
        (PROTOCOL_DIR / "annotation_manifest_template.json").read_text(encoding="utf-8")
    )
    assert ann.expert_review_complete is False

    raw_failures = json.loads((PROTOCOL_DIR / "failure_fixtures.json").read_text(encoding="utf-8"))
    events = [FailureEvent.model_validate(item) for item in raw_failures]
    dist = summarize_failures(events)
    assert dist.total_failures == len(FailureCategory)
    assert set(dist.counts_by_category) == {c.value for c in FailureCategory}
