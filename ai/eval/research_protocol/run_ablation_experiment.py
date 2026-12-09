"""Isolated per-arm, per-repository offline experiment runner on benchmark_real_v4 (20 OSS repos).

Runs strictly controlled, unconfounded offline ablations inside `run_comprehensive_analysis`
pipeline (identical snapshot, file budget, detectors, verifier, and scoring):
- `deterministic_only` (enable_cir=True, enable_grounding_gate=True)
- `no_grounding_gate_UNSAFE_EVAL_ONLY` (enable_cir=True, enable_grounding_gate=False)
- `no_cir_UNSAFE_EVAL_ONLY` (enable_cir=False, enable_grounding_gate=True)

Also feeds each repository's ACTUAL `AnalysisReport` (never a synthetic template) into
`recommend_architecture`, BM25 policy retrieval, Terraform/CFN/CI/CD generators, guardrails,
and deployment binding, and exports Holm-Bonferroni adjusted paired comparisons.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[3]
AI_DIR = ROOT / "ai"
PROTOCOL_DIR = Path(__file__).resolve().parent
BENCH_DIR = AI_DIR / "eval" / "benchmark_real_v4"

sys.path.insert(0, str(AI_DIR / "src"))
sys.path.insert(0, str(AI_DIR))

from cloudpilot_ai.analysis.policy import PolicyParams  # noqa: E402
from cloudpilot_ai.architecture.recommender import recommend_architecture  # noqa: E402
from cloudpilot_ai.aws.policy_rag import retrieve_policies  # noqa: E402
from cloudpilot_ai.contracts import (  # noqa: E402
    AnalysisReport,
    AnalysisRequest,
    RepositoryRef,
    WorkloadProfile,
)
from cloudpilot_ai.deployment.cfn_generator import (  # noqa: E402
    generate_cfn_template,
    validate_cfn_template,
)
from cloudpilot_ai.deployment.cicd_generator import (  # noqa: E402
    generate_github_actions,
    validate_cicd_artifact,
)
from cloudpilot_ai.deployment.deployment_binding import ecs_bindings  # noqa: E402
from cloudpilot_ai.deployment.tf_generator import (  # noqa: E402
    generate_tf_template,
    validate_tf_template,
)
from cloudpilot_ai.evaluation.ablations import (  # noqa: E402
    AblationConfig,
    RepoEvalObservation,
    score_ablation_arm,
)
from cloudpilot_ai.evaluation.schemas import (  # noqa: E402
    FailureCategory,
    FailureEvent,
    build_reproducibility_manifest,
    sha256_file,
    summarize_failures,
)
from cloudpilot_ai.evaluation.statistics import (  # noqa: E402
    compare_paired_samples,
    holm_bonferroni_adjust,
    mcnemar_exact_p,
    stratify_metric,
    summarize_metric,
)
from cloudpilot_ai.intelligence import ArtifactCache  # noqa: E402
from cloudpilot_ai.ontology import benchmark_type_of_detected_service  # noqa: E402
from cloudpilot_ai.pipelines import run_comprehensive_analysis  # noqa: E402
from cloudpilot_ai.ports import FileEntry, FileListing  # noqa: E402
from cloudpilot_ai.verification.architecture_guardrails import (  # noqa: E402
    verify_architecture_guardrails,
)


class LocalCloneGateway:
    """Read-only RepositoryGateway backed by a local pinned clone."""

    def __init__(self, root: Path, max_files: int = 2000) -> None:
        self._root = root
        self._max_files = max_files

    def list_files(self) -> FileListing:
        entries: list[FileEntry] = []
        truncated = False
        for path in sorted(self._root.rglob("*")):
            if ".git" in path.parts or not path.is_file():
                continue
            rel = path.relative_to(self._root).as_posix()
            try:
                size = path.stat().st_size
            except OSError:
                continue
            entries.append(FileEntry(path=rel, size=size))
            if len(entries) >= self._max_files:
                truncated = True
                break
        return FileListing(entries=entries, truncated=truncated)

    def read_file(self, path: str, max_bytes: int) -> bytes:
        target = (self._root / path).resolve()
        if not str(target).startswith(str(self._root.resolve())):
            raise ValueError(f"Path escapes repository root: {path}")
        with target.open("rb") as fh:
            return fh.read(max_bytes)


def _git_output(args: list[str]) -> str:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        return proc.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


OFFLINE_ARMS: tuple[AblationConfig, ...] = (
    AblationConfig(
        arm="deterministic_only",
        unsafe_eval_only=False,
        cir_enabled=True,
        grounding_gate_enabled=True,
        selective_llm_enabled=False,
    ),
    AblationConfig(
        arm="no_grounding_gate_UNSAFE_EVAL_ONLY",
        unsafe_eval_only=True,
        cir_enabled=True,
        grounding_gate_enabled=False,
        selective_llm_enabled=False,
    ),
    AblationConfig(
        arm="no_cir_UNSAFE_EVAL_ONLY",
        unsafe_eval_only=True,
        cir_enabled=False,
        grounding_gate_enabled=True,
        selective_llm_enabled=False,
    ),
)


def _extract_primary(report: AnalysisReport) -> tuple[str | None, int | None]:
    if not report.services:
        return None, None
    svc = report.services[0].model_dump(mode="json")
    return benchmark_type_of_detected_service(svc), svc.get("port")


def run_offline_experiment(output_dir: Path | None = None) -> dict[str, Any]:
    out_dir = output_dir or (PROTOCOL_DIR / "experiment_output")
    out_dir.mkdir(parents=True, exist_ok=True)

    manifest_rows = json.loads((BENCH_DIR / "manifest.json").read_text(encoding="utf-8"))
    labels = json.loads((BENCH_DIR / "labels_real_v4.json").read_text(encoding="utf-8"))
    clones_dir = BENCH_DIR / "clones"

    per_repo_records: list[dict[str, Any]] = []
    arm_observations: dict[str, list[RepoEvalObservation]] = {}
    arm_failures: dict[str, list[FailureEvent]] = {}
    arm_accuracy_vectors: dict[str, list[float]] = {}
    arm_cir_findings_vectors: dict[str, list[float]] = {}
    actual_reports: dict[str, AnalysisReport] = {}
    repo_shas: dict[str, str] = {}

    for eval_cfg in OFFLINE_ARMS:
        obs_list: list[RepoEvalObservation] = []
        fail_list: list[FailureEvent] = []
        acc_vec: list[float] = []
        cir_vec: list[float] = []

        for row in manifest_rows:
            slug = row["slug"]
            repo_name = row["repo"]
            sha = row["commit_sha"]
            stratum = row["stratum"]
            repo_shas[repo_name] = sha
            clone_path = clones_dir / slug
            if not clone_path.exists():
                continue

            label = labels.get(slug, {})
            exp_type = label.get("expected_service_type")
            exp_port = label.get("expected_port")
            exp_abstain = bool(label.get("expected_abstain", False))

            req = AnalysisRequest(
                job_id=uuid4(),
                correlation_id=f"offline-{eval_cfg.arm}-{slug}",
                repository=RepositoryRef(owner="bench", name=slug, branch="main", commit_sha=sha),
                github_installation_ref="bench",
            )
            t0 = time.monotonic()
            out = run_comprehensive_analysis(
                req,
                repository=LocalCloneGateway(clone_path),
                llm=None,
                policy=PolicyParams.deterministic_only(),
                cache=ArtifactCache(),
                enable_grounding_gate=eval_cfg.grounding_gate_enabled,
                enable_cir=eval_cfg.cir_enabled,
            )
            latency_ms = round((time.monotonic() - t0) * 1000.0, 2)
            if eval_cfg.arm == "deterministic_only":
                actual_reports[repo_name] = out.report

            pred_type, pred_port = _extract_primary(out.report)
            abstained = bool(out.report.missing_info)
            type_ok = (pred_type == exp_type) if exp_type is not None else True
            port_ok = (pred_port == exp_port) if exp_port is not None else True
            exact = (abstained or pred_type is None) if exp_abstain else (type_ok and port_ok)

            fail_cat: FailureCategory | None = None
            if out.partial_errors:
                fail_cat = FailureCategory.PARSER_FAILURE
            elif not exact:
                fail_cat = (
                    FailureCategory.MISSING_EVIDENCE
                    if (abstained or pred_type is None)
                    else FailureCategory.CROSS_LAYER_INFERENCE_FAILURE
                )

            if fail_cat is not None:
                fail_list.append(
                    FailureEvent(
                        repository=repo_name,
                        stage="ANALYZE",
                        category=fail_cat,
                        message=(
                            f"pred=({pred_type}, {pred_port}) vs exp=({exp_type}, {exp_port})"
                        ),
                        arm=eval_cfg.arm,
                    )
                )

            findings_n = len(out.comprehensive.findings)
            unverified_n = len(out.comprehensive.unverified_findings)
            obs = RepoEvalObservation(
                repository=repo_name,
                true_positives=1 if exact else 0,
                false_positives=0 if exact else (1 if pred_type else 0),
                false_negatives=0 if exact else (1 if not exp_abstain else 0),
                exact_match=exact,
                total_claims=findings_n + unverified_n,
                unsupported_claims=unverified_n,
                artifact_valid=not bool(out.partial_errors),
                deployment_success=None,
                llm_calls=0,
                prompt_tokens=0,
                completion_tokens=0,
                latency_ms=latency_ms,
                estimated_cost_usd=0.0,
                failure_category=fail_cat,
            )
            obs_list.append(obs)
            acc_vec.append(1.0 if exact else 0.0)
            cir_vec.append(float(findings_n))
            per_repo_records.append(
                {
                    "arm": eval_cfg.arm,
                    "unsafe_eval_only": eval_cfg.unsafe_eval_only,
                    "cir_enabled": eval_cfg.cir_enabled,
                    "grounding_gate_enabled": eval_cfg.grounding_gate_enabled,
                    "repository": repo_name,
                    "commit_sha": sha,
                    "stratum": stratum,
                    "expected_service_type": exp_type,
                    "expected_port": exp_port,
                    "expected_abstain": exp_abstain,
                    "predicted_service_type": pred_type,
                    "predicted_port": pred_port,
                    "abstained": abstained,
                    "exact_match": exact,
                    "cir_findings_count": findings_n,
                    "unverified_count": unverified_n,
                    "latency_ms": latency_ms,
                    "failure_category": fail_cat.value if fail_cat else None,
                }
            )

        arm_observations[eval_cfg.arm] = obs_list
        arm_failures[eval_cfg.arm] = fail_list
        arm_accuracy_vectors[eval_cfg.arm] = acc_vec
        arm_cir_findings_vectors[eval_cfg.arm] = cir_vec

    per_repo_path = out_dir / "per_repo_results.jsonl"
    per_repo_path.write_text(
        "\n".join(json.dumps(r, sort_keys=True) for r in per_repo_records) + "\n",
        encoding="utf-8",
    )

    arm_summaries = {}
    for eval_cfg in OFFLINE_ARMS:
        obs_list = arm_observations[eval_cfg.arm]
        metrics = score_ablation_arm(eval_cfg, obs_list)
        arm_recs = [r for r in per_repo_records if r["arm"] == eval_cfg.arm]
        by_stratum = stratify_metric(
            arm_recs,
            category_fn=lambda r: str(r["stratum"]),
            value_fn=lambda r: 1.0 if r["exact_match"] else 0.0,
        )
        arm_summaries[eval_cfg.arm] = {
            "metrics": metrics.model_dump(mode="json"),
            "accuracy_stats": summarize_metric(arm_accuracy_vectors[eval_cfg.arm]).model_dump(
                mode="json"
            ),
            "cir_findings_stats": summarize_metric(
                arm_cir_findings_vectors[eval_cfg.arm]
            ).model_dump(mode="json"),
            "latency_ms_stats": summarize_metric([o.latency_ms for o in obs_list]).model_dump(
                mode="json"
            ),
            "accuracy_by_stratum": {k: v.model_dump(mode="json") for k, v in by_stratum.items()},
            "empirical_failure_distribution": summarize_failures(
                arm_failures[eval_cfg.arm]
            ).model_dump(mode="json"),
        }

    # Paired comparisons with Holm-Bonferroni multiple-comparison adjustment
    raw_pairs = [
        (
            "service_accuracy:det_vs_no_grounding_gate",
            arm_accuracy_vectors["no_grounding_gate_UNSAFE_EVAL_ONLY"],
            arm_accuracy_vectors["deterministic_only"],
            True,
        ),
        (
            "service_accuracy:det_vs_no_cir_isolated",
            arm_accuracy_vectors["no_cir_UNSAFE_EVAL_ONLY"],
            arm_accuracy_vectors["deterministic_only"],
            True,
        ),
        (
            "cir_diagnostic_findings:det_vs_no_cir_isolated",
            arm_cir_findings_vectors["no_cir_UNSAFE_EVAL_ONLY"],
            arm_cir_findings_vectors["deterministic_only"],
            False,
        ),
    ]
    paired_comparisons: dict[str, dict[str, Any]] = {}
    raw_p_map: dict[str, float] = {}
    for comp_name, b_vec, p_vec, is_binary in raw_pairs:
        comp = compare_paired_samples(b_vec, p_vec).model_dump(mode="json")
        if is_binary:
            only_b = sum(1 for b, p in zip(b_vec, p_vec, strict=True) if b > p)
            only_p = sum(1 for b, p in zip(b_vec, p_vec, strict=True) if p > b)
            comp["mcnemar_exact_p"] = mcnemar_exact_p(only_b, only_p)
            comp["only_baseline_correct"] = only_b
            comp["only_proposed_correct"] = only_p
        else:
            comp["mcnemar_exact_p"] = None
            comp["only_baseline_correct"] = None
            comp["only_proposed_correct"] = None
        paired_comparisons[comp_name] = comp
        raw_p_map[comp_name] = float(comp["sign_test_p_value"] or 1.0)

    holm_adj = holm_bonferroni_adjust(raw_p_map)
    for comp_name, adj_p in holm_adj.items():
        paired_comparisons[comp_name]["holm_bonferroni_p"] = adj_p
        paired_comparisons[comp_name]["significant_after_holm_0_05"] = adj_p < 0.05

    # Real repository-derived IaC/CI/CD/guardrail/BM25 evaluation (using ACTUAL AnalysisReports)
    real_iac_records: list[dict[str, Any]] = []
    wp = WorkloadProfile(expected_users=10_000, peak_to_avg_ratio=3.0, region="us-east-1")
    for repo_name, report in sorted(actual_reports.items()):
        t0 = time.monotonic()
        try:
            plan = recommend_architecture(report, source_analysis_id=uuid4(), workload_profile=wp)
            t_ret = time.monotonic()
            bm25_policies = retrieve_policies(plan.components, workload_profile=wp, top_k=3)
            ret_ms = round((time.monotonic() - t_ret) * 1000.0, 3)
            guardrail_res = verify_architecture_guardrails(plan)
            tf_valid = validate_tf_template(generate_tf_template(plan)).valid
            cfn_res = validate_cfn_template(generate_cfn_template(plan))
            try:
                gh_yaml = generate_github_actions(
                    plan, service_name="bench-app", include_staging=True
                )
                cicd_staged_valid: bool | None = validate_cicd_artifact(
                    "github_actions", gh_yaml
                ).valid
                cicd_note = "staged"
            except ValueError as exc:
                # Expected guard for non-ECS or multi-ECS repositories
                gh_direct = generate_github_actions(
                    plan, service_name="bench-app", include_staging=False
                )
                cicd_staged_valid = validate_cicd_artifact("github_actions", gh_direct).valid
                cicd_note = f"direct_fallback:{exc}"
            try:
                binding_ok = bool(ecs_bindings(plan)) or not any(
                    c.type.value == "ecs_service" for c in plan.components
                )
            except ValueError:
                binding_ok = False
            real_iac_records.append(
                {
                    "repository": repo_name,
                    "detected_services": len(report.services),
                    "components_generated": len(plan.components),
                    "bm25_policies_retrieved": len(bm25_policies),
                    "bm25_retrieval_ms": ret_ms,
                    "guardrails_passed": guardrail_res.passed,
                    "tf_valid": tf_valid,
                    "cfn_valid": cfn_res.valid,
                    "cfn_validator": cfn_res.validator,
                    "cicd_valid": cicd_staged_valid,
                    "cicd_mode": cicd_note,
                    "binding_valid": binding_ok,
                    "error": None,
                    "total_ms": round((time.monotonic() - t0) * 1000.0, 2),
                }
            )
        except Exception as exc:
            real_iac_records.append(
                {
                    "repository": repo_name,
                    "detected_services": len(report.services),
                    "components_generated": 0,
                    "bm25_policies_retrieved": 0,
                    "bm25_retrieval_ms": 0.0,
                    "guardrails_passed": False,
                    "tf_valid": False,
                    "cfn_valid": False,
                    "cfn_validator": "none",
                    "cicd_valid": False,
                    "cicd_mode": "error",
                    "binding_valid": False,
                    "error": str(exc),
                    "total_ms": round((time.monotonic() - t0) * 1000.0, 2),
                }
            )

    paired_md_lines = [
        "# Isolated Paired Statistical Comparisons (Offline benchmark_real_v4, n=20)",
        "",
        "All arms execute inside the same `run_comprehensive_analysis` pipeline with identical "
        "snapshots, file budgets, detectors, verifiers, and scoring; only `enable_cir` or "
        "`enable_grounding_gate` varies.",
        "",
        (
            "| Comparison | n | Baseline Mean | Proposed Mean | Mean Diff | "
            "Cohen's d | Sign Test p | Holm-Bonf p | McNemar p |"
        ),
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, c in paired_comparisons.items():
        paired_md_lines.append(
            f"| {name} | {c['n']} | {c['baseline_mean']} | {c['proposed_mean']} | "
            f"{c['mean_difference']} | {c['cohens_d']} | {c['sign_test_p_value']} | "
            f"{c['holm_bonferroni_p']} | {c['mcnemar_exact_p']} |"
        )
    paired_md_path = out_dir / "paired_comparisons_table.md"
    paired_md_path.write_text("\n".join(paired_md_lines) + "\n", encoding="utf-8")

    n_iac = max(1, len(real_iac_records))
    summary_path = out_dir / "ablation_summary.json"
    summary_payload = {
        "execution_mode": "offline",
        "benchmark": "benchmark_real_v4",
        "scope_note": (
            "Unconfounded offline analysis/CIR ablation and real repository-derived "
            "architecture/IaC/CI/CD validation; does not include live AWS apply, health, "
            "rollback, or drift execution."
        ),
        "repositories_evaluated": len(arm_observations["deterministic_only"]),
        "arms": arm_summaries,
        "paired_comparisons": paired_comparisons,
        "real_repo_iac_and_retrieval_summary": {
            "repositories": len(real_iac_records),
            "tf_valid_rate": round(sum(1 for r in real_iac_records if r["tf_valid"]) / n_iac, 4),
            "cfn_valid_rate": round(sum(1 for r in real_iac_records if r["cfn_valid"]) / n_iac, 4),
            "cicd_valid_rate": round(
                sum(1 for r in real_iac_records if r["cicd_valid"]) / n_iac, 4
            ),
            "guardrails_pass_rate": round(
                sum(1 for r in real_iac_records if r["guardrails_passed"]) / n_iac, 4
            ),
            "binding_valid_rate": round(
                sum(1 for r in real_iac_records if r["binding_valid"]) / n_iac, 4
            ),
            "errors": sum(1 for r in real_iac_records if r["error"]),
            "bm25_retrieval_ms": summarize_metric(
                [float(r["bm25_retrieval_ms"]) for r in real_iac_records]
            ).model_dump(mode="json"),
            "per_repo": real_iac_records,
        },
    }
    summary_path.write_text(json.dumps(summary_payload, indent=2), encoding="utf-8")

    price_file = (
        AI_DIR
        / "src"
        / "cloudpilot_ai"
        / "architecture"
        / "prices"
        / "aws-us-east-1-rate-evidence.json"
    )
    manifest = build_reproducibility_manifest(
        execution_mode="offline",
        source_branch=_git_output(["branch", "--show-current"]),
        source_commit=_git_output(["rev-parse", "HEAD"]),
        repository_commit_shas=repo_shas,
        benchmark_version="real_v4_2026-12-08",
        policy_corpus_version="aws-waf-2026-12",
        aws_price_snapshot="aws-us-east-1-rate-evidence.json",
        pricing_snapshot_sha256=sha256_file(price_file) if price_file.exists() else None,
        lockfile_paths={
            "backend_requirements": ROOT / "backend" / "requirements.txt",
            "ai_pyproject": AI_DIR / "pyproject.toml",
        },
        output_artifacts={
            "per_repo_results": per_repo_path,
            "ablation_summary": summary_path,
            "paired_comparisons_table": paired_md_path,
        },
    )
    manifest_path = out_dir / "reproducibility_manifest.json"
    manifest_path.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")

    return {
        "repositories_evaluated": len(arm_observations["deterministic_only"]),
        "arms": {
            arm: {
                "accuracy": data["metrics"]["accuracy"],
                "cir_findings_mean": data["cir_findings_stats"]["mean"],
                "mean_latency_ms": data["latency_ms_stats"]["mean"],
                "empirical_failures": data["empirical_failure_distribution"]["total_failures"],
            }
            for arm, data in arm_summaries.items()
        },
        "real_repo_iac": {
            k: v
            for k, v in (
                summary_payload["real_repo_iac_and_retrieval_summary"].items()
                if isinstance(summary_payload["real_repo_iac_and_retrieval_summary"], dict)
                else ()
            )
            if k != "per_repo"
        },
        "output_dir": str(out_dir),
    }


if __name__ == "__main__":
    print(json.dumps(run_offline_experiment(), indent=2))
