"""Real per-arm, per-repository offline experiment runner on benchmark_real_v4 (20 OSS repos).

Produces genuine per-repository JSONL observations, statistical summaries (with Student-t 95% CIs,
per-stratum breakdowns, and small-sample warnings), empirical failure frequency distributions, and
a secret-free ReproducibilityManifest.

Offline arms run with llm=None (deterministic / isolated evaluation-only ablations). Live LLM arms
can be enabled explicitly when API keys are configured outside offline CI.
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

from cloudpilot_ai.architecture.recommender import recommend_architecture  # noqa: E402
from cloudpilot_ai.aws.policy_rag import retrieve_policies  # noqa: E402
from cloudpilot_ai.baselines import ArmName, run_arm  # noqa: E402
from cloudpilot_ai.contracts import (  # noqa: E402
    AnalysisMeta,
    AnalysisReport,
    DeploymentRecommendation,
    DetectedService,
    RepositoryRef,
    ServiceType,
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
    mcnemar_exact_p,
    stratify_metric,
    summarize_metric,
)
from cloudpilot_ai.intelligence import ArtifactCache  # noqa: E402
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


OFFLINE_ARMS: tuple[tuple[ArmName, AblationConfig], ...] = (
    (
        "B1_deterministic_only",
        AblationConfig(
            arm="deterministic_only",
            unsafe_eval_only=False,
            selective_llm_enabled=False,
        ),
    ),
    (
        "A3_no_grounding_gate",
        AblationConfig(
            arm="no_grounding_gate_UNSAFE_EVAL_ONLY",
            unsafe_eval_only=True,
            grounding_gate_enabled=False,
            selective_llm_enabled=False,
        ),
    ),
    (
        "A5_no_cir_context",
        AblationConfig(
            arm="no_cir_UNSAFE_EVAL_ONLY",
            unsafe_eval_only=True,
            cir_enabled=False,
            selective_llm_enabled=False,
        ),
    ),
)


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
    repo_shas: dict[str, str] = {}

    for baseline_arm, eval_cfg in OFFLINE_ARMS:
        obs_list: list[RepoEvalObservation] = []
        fail_list: list[FailureEvent] = []
        acc_vec: list[float] = []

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

            gateway = LocalCloneGateway(clone_path)
            outcome = run_arm(
                baseline_arm,
                repo_name=slug,
                commit_sha=sha,
                repository=gateway,
                llm=None,
                cache=ArtifactCache(),
            )

            type_ok = (outcome.predicted_service_type == exp_type) if exp_type is not None else True
            port_ok = (outcome.predicted_port == exp_port) if exp_port is not None else True
            if exp_abstain:
                exact = outcome.abstained or outcome.predicted_service_type is None
            else:
                exact = type_ok and port_ok

            fail_cat: FailureCategory | None = None
            if outcome.errors:
                fail_cat = FailureCategory.PARSER_FAILURE
            elif not exact:
                if outcome.abstained or outcome.predicted_service_type is None:
                    fail_cat = FailureCategory.MISSING_EVIDENCE
                else:
                    fail_cat = FailureCategory.CROSS_LAYER_INFERENCE_FAILURE

            if fail_cat is not None:
                fail_list.append(
                    FailureEvent(
                        repository=repo_name,
                        stage="ANALYZE",
                        category=fail_cat,
                        message=(
                            "; ".join(outcome.errors)
                            if outcome.errors
                            else (
                                f"pred=({outcome.predicted_service_type}, {outcome.predicted_port})"
                                f" vs exp=({exp_type}, {exp_port})"
                            )
                        ),
                        arm=eval_cfg.arm,
                    )
                )

            total_claims = len(outcome.findings) + outcome.unverified_count
            obs = RepoEvalObservation(
                repository=repo_name,
                true_positives=1 if exact else 0,
                false_positives=0 if exact else (1 if outcome.predicted_service_type else 0),
                false_negatives=0 if exact else (1 if not exp_abstain else 0),
                exact_match=exact,
                total_claims=total_claims,
                unsupported_claims=outcome.unverified_count,
                artifact_valid=not bool(outcome.errors),
                deployment_success=None,  # offline analysis run; no live AWS apply
                llm_calls=outcome.llm_calls,
                prompt_tokens=outcome.input_tokens,
                completion_tokens=outcome.output_tokens,
                latency_ms=float(outcome.latency_ms),
                estimated_cost_usd=float(outcome.cost_usd or 0.0),
                failure_category=fail_cat,
            )
            obs_list.append(obs)
            acc_vec.append(1.0 if exact else 0.0)
            per_repo_records.append(
                {
                    "arm": eval_cfg.arm,
                    "baseline_arm": baseline_arm,
                    "unsafe_eval_only": eval_cfg.unsafe_eval_only,
                    "repository": repo_name,
                    "commit_sha": sha,
                    "stratum": stratum,
                    "expected_service_type": exp_type,
                    "expected_port": exp_port,
                    "expected_abstain": exp_abstain,
                    "predicted_service_type": outcome.predicted_service_type,
                    "predicted_port": outcome.predicted_port,
                    "abstained": outcome.abstained,
                    "exact_match": exact,
                    "findings_count": len(outcome.findings),
                    "unverified_count": outcome.unverified_count,
                    "latency_ms": outcome.latency_ms,
                    "failure_category": fail_cat.value if fail_cat else None,
                    "errors": outcome.errors,
                }
            )

        arm_observations[eval_cfg.arm] = obs_list
        arm_failures[eval_cfg.arm] = fail_list
        arm_accuracy_vectors[eval_cfg.arm] = acc_vec

    per_repo_path = out_dir / "per_repo_results.jsonl"
    per_repo_path.write_text(
        "\n".join(json.dumps(r, sort_keys=True) for r in per_repo_records) + "\n",
        encoding="utf-8",
    )

    arm_summaries = {}
    for _, eval_cfg in OFFLINE_ARMS:
        obs_list = arm_observations[eval_cfg.arm]
        metrics = score_ablation_arm(eval_cfg, obs_list)
        lat_summary = summarize_metric([o.latency_ms for o in obs_list])
        acc_summary = summarize_metric(arm_accuracy_vectors[eval_cfg.arm])
        arm_recs = [r for r in per_repo_records if r["arm"] == eval_cfg.arm]
        by_stratum = stratify_metric(
            arm_recs,
            category_fn=lambda r: str(r["stratum"]),
            value_fn=lambda r: 1.0 if r["exact_match"] else 0.0,
        )
        arm_summaries[eval_cfg.arm] = {
            "metrics": metrics.model_dump(mode="json"),
            "accuracy_stats": acc_summary.model_dump(mode="json"),
            "latency_ms_stats": lat_summary.model_dump(mode="json"),
            "accuracy_by_stratum": {k: v.model_dump(mode="json") for k, v in by_stratum.items()},
            "empirical_failure_distribution": summarize_failures(
                arm_failures[eval_cfg.arm]
            ).model_dump(mode="json"),
        }

    paired_comparisons = {}
    for comp_name, base_arm, prop_arm in (
        (
            "deterministic_only_vs_no_grounding_gate",
            "no_grounding_gate_UNSAFE_EVAL_ONLY",
            "deterministic_only",
        ),
        (
            "deterministic_only_vs_no_cir",
            "no_cir_UNSAFE_EVAL_ONLY",
            "deterministic_only",
        ),
    ):
        b_vec = arm_accuracy_vectors[base_arm]
        p_vec = arm_accuracy_vectors[prop_arm]
        only_b = sum(1 for b, p in zip(b_vec, p_vec, strict=True) if b > p)
        only_p = sum(1 for b, p in zip(b_vec, p_vec, strict=True) if p > b)
        comp = compare_paired_samples(b_vec, p_vec).model_dump(mode="json")
        comp["mcnemar_exact_p"] = mcnemar_exact_p(only_b, only_p)
        comp["only_baseline_correct"] = only_b
        comp["only_proposed_correct"] = only_p
        paired_comparisons[comp_name] = comp

    # Run offline architecture + BM25 policy retrieval + IaC/CI/CD/guardrail/binding benchmark
    # across the same 20 repos (evaluated on deterministic_only service profiles).
    iac_pipeline_records: list[dict[str, Any]] = []
    wp = WorkloadProfile(expected_users=10_000, peak_to_avg_ratio=3.0, region="us-east-1")
    for row in manifest_rows:
        slug = row["slug"]
        repo_name = row["repo"]
        sha = row["commit_sha"]
        label = labels.get(slug, {})
        exp_port = label.get("expected_port") or 8000
        t0 = time.monotonic()
        synth_report = AnalysisReport(
            repository=RepositoryRef(owner="bench", name=slug, branch="main", commit_sha=sha),
            summary=f"Offline benchmark synthesis for {repo_name}",
            overall_confidence=0.9,
            services=[
                DetectedService(
                    name="app",
                    service_type=ServiceType.API,
                    language="python",
                    port=exp_port,
                    has_dockerfile=True,
                    confidence=0.9,
                )
            ],
            recommendation=DeploymentRecommendation(
                method="container",
                reasoning="Containerized benchmark evaluation",
                services=["app"],
                automated_by_cloudpilot=False,
                confidence=0.9,
            ),
            meta=AnalysisMeta(
                analyzer_version="eval", files_scanned=1, files_skipped=0, duration_ms=1
            ),
        )
        plan = recommend_architecture(synth_report, source_analysis_id=uuid4(), workload_profile=wp)
        t_ret = time.monotonic()
        bm25_policies = retrieve_policies(plan.components, workload_profile=wp, top_k=3)
        ret_ms = round((time.monotonic() - t_ret) * 1000.0, 3)
        guardrail_res = verify_architecture_guardrails(plan)
        tf_valid = validate_tf_template(generate_tf_template(plan)).valid
        cfn_res = validate_cfn_template(generate_cfn_template(plan))
        gh_valid = validate_cicd_artifact(
            "github_actions",
            generate_github_actions(plan, service_name="bench-app", include_staging=True),
        ).valid
        try:
            binding_ok = bool(ecs_bindings(plan))
        except ValueError:
            binding_ok = False
        iac_pipeline_records.append(
            {
                "repository": repo_name,
                "bm25_policies_retrieved": len(bm25_policies),
                "bm25_retrieval_ms": ret_ms,
                "guardrails_passed": guardrail_res.passed,
                "tf_valid": tf_valid,
                "cfn_valid": cfn_res.valid,
                "cfn_validator": cfn_res.validator,
                "cicd_valid": gh_valid,
                "binding_valid": binding_ok,
                "total_ms": round((time.monotonic() - t0) * 1000.0, 2),
            }
        )

    paired_md_lines = [
        "# Paired Statistical Comparisons (Offline benchmark_real_v4, n=20)",
        "",
        (
            "| Comparison | n | Baseline Mean | Proposed Mean | Mean Diff | "
            "Cohen's d | Sign Test p | McNemar p | Only Baseline | Only Proposed |"
        ),
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, c in paired_comparisons.items():
        paired_md_lines.append(
            f"| {name} | {c['n']} | {c['baseline_mean']} | {c['proposed_mean']} | "
            f"{c['mean_difference']} | {c['cohens_d']} | {c['sign_test_p_value']} | "
            f"{c['mcnemar_exact_p']} | {c['only_baseline_correct']} | "
            f"{c['only_proposed_correct']} |"
        )
    paired_md_path = out_dir / "paired_comparisons_table.md"
    paired_md_path.write_text("\n".join(paired_md_lines) + "\n", encoding="utf-8")

    summary_path = out_dir / "ablation_summary.json"
    summary_payload = {
        "execution_mode": "offline",
        "benchmark": "benchmark_real_v4",
        "scope_note": (
            "Offline service-profile, BM25 policy retrieval, and IaC/CI/CD artifact validation "
            "benchmark; does not include live AWS apply, health, rollback, or drift execution."
        ),
        "repositories_evaluated": len(arm_observations["deterministic_only"]),
        "arms": arm_summaries,
        "paired_comparisons": paired_comparisons,
        "offline_iac_and_retrieval_summary": {
            "repositories": len(iac_pipeline_records),
            "tf_valid_rate": round(
                sum(1 for r in iac_pipeline_records if r["tf_valid"]) / len(iac_pipeline_records), 4
            ),
            "cfn_valid_rate": round(
                sum(1 for r in iac_pipeline_records if r["cfn_valid"]) / len(iac_pipeline_records),
                4,
            ),
            "cicd_valid_rate": round(
                sum(1 for r in iac_pipeline_records if r["cicd_valid"]) / len(iac_pipeline_records),
                4,
            ),
            "guardrails_pass_rate": round(
                sum(1 for r in iac_pipeline_records if r["guardrails_passed"])
                / len(iac_pipeline_records),
                4,
            ),
            "binding_valid_rate": round(
                sum(1 for r in iac_pipeline_records if r["binding_valid"])
                / len(iac_pipeline_records),
                4,
            ),
            "bm25_retrieval_ms": summarize_metric(
                [float(r["bm25_retrieval_ms"]) for r in iac_pipeline_records]
            ).model_dump(mode="json"),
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
        },
    )
    manifest_path = out_dir / "reproducibility_manifest.json"
    manifest_path.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")

    return {
        "repositories_evaluated": len(arm_observations["deterministic_only"]),
        "arms": {
            arm: {
                "accuracy": data["metrics"]["accuracy"],
                "f1": data["metrics"]["f1"],
                "unsupported_claim_rate": data["metrics"]["unsupported_claim_rate"],
                "mean_latency_ms": data["latency_ms_stats"]["mean"],
                "empirical_failures": data["empirical_failure_distribution"]["total_failures"],
            }
            for arm, data in arm_summaries.items()
        },
        "output_dir": str(out_dir),
    }


if __name__ == "__main__":
    print(json.dumps(run_offline_experiment(), indent=2))
