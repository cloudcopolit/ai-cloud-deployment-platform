"""Reproducible smoke runner for CloudPilot's research evaluation protocol.

Runs deterministic, offline-safe checks (no live AWS/LLM calls, no fabricated expert data):
1. Validates benchmark_metadata.json and audits prompt/policy data leakage.
2. Validates annotation_manifest_template.json and human_eval_protocol.json.
3. Executes the controlled 13-case adversarial/safety evaluation suite.
4. Summarizes the 15-category failure taxonomy fixtures.
5. Emits a secret-free reproducibility_manifest.json and research_smoke_summary.json.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from cloudpilot_ai.evaluation.adversarial import run_adversarial_suite
from cloudpilot_ai.evaluation.benchmark_integrity import (
    BenchmarkMetadata,
    audit_benchmark_integrity,
)
from cloudpilot_ai.evaluation.human_eval import (
    HumanEvaluationSession,
    summarize_human_evaluation,
)
from cloudpilot_ai.evaluation.schemas import (
    AnnotationManifest,
    FailureEvent,
    build_reproducibility_manifest,
    summarize_failures,
)

ROOT = Path(__file__).resolve().parents[3]
PROTOCOL_DIR = Path(__file__).resolve().parent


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


def run_smoke(output_dir: Path | None = None) -> dict[str, object]:
    out = output_dir or (PROTOCOL_DIR / "smoke_output")
    out.mkdir(parents=True, exist_ok=True)

    meta = BenchmarkMetadata.model_validate_json(
        (PROTOCOL_DIR / "benchmark_metadata.json").read_text(encoding="utf-8")
    )
    prompt_files = list((ROOT / "ai" / "src" / "cloudpilot_ai").rglob("*.py"))
    policy_files = list((ROOT / "ai" / "src" / "cloudpilot_ai" / "aws").rglob("*.json"))
    integrity = audit_benchmark_integrity(
        meta,
        prompt_and_code_paths=prompt_files,
        policy_corpus_paths=policy_files,
    )

    ann = AnnotationManifest.model_validate_json(
        (PROTOCOL_DIR / "annotation_manifest_template.json").read_text(encoding="utf-8")
    )
    human_session = HumanEvaluationSession.model_validate_json(
        (PROTOCOL_DIR / "human_eval_protocol.json").read_text(encoding="utf-8")
    )
    human_summary = summarize_human_evaluation(human_session)

    adversarial = run_adversarial_suite()
    failure_raw = json.loads((PROTOCOL_DIR / "failure_fixtures.json").read_text(encoding="utf-8"))
    failure_events = [FailureEvent.model_validate(item) for item in failure_raw]
    failure_dist = summarize_failures(failure_events)

    summary_path = out / "research_smoke_summary.json"
    summary_payload = {
        "benchmark_integrity": integrity.model_dump(mode="json"),
        "annotation_manifest_expert_review_complete": ann.expert_review_complete,
        "human_evaluation": human_summary.model_dump(mode="json"),
        "adversarial_safety": adversarial.model_dump(mode="json"),
        "failure_taxonomy_fixtures": failure_dist.model_dump(mode="json"),
    }
    summary_path.write_text(json.dumps(summary_payload, indent=2), encoding="utf-8")

    manifest = build_reproducibility_manifest(
        source_branch=_git_output(["branch", "--show-current"]),
        source_commit=_git_output(["rev-parse", "HEAD"]),
        repository_commit_shas={r.repository: r.commit_sha for r in meta.repositories},
        benchmark_version=meta.benchmark_version,
        policy_corpus_version="aws-waf-2026-12",
        aws_price_snapshot="aws-us-east-1-rate-evidence.json",
        llm_provider="deterministic",
        llm_model="none",
        prompt_version="v1",
        temperature=0.0,
        decoding_settings={"deterministic": True},
        random_seed=42,
        output_artifacts={"research_smoke_summary": summary_path},
    )
    manifest_path = out / "reproducibility_manifest.json"
    manifest_path.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
    return {
        "summary_path": str(summary_path),
        "manifest_path": str(manifest_path),
        "benchmark_valid": integrity.valid,
        "leakage_count": len(integrity.leakage_findings),
        "adversarial_detection_rate": adversarial.detection_rate,
        "adversarial_fpr": adversarial.false_positive_rate,
        "human_eval_status": human_summary.status,
    }


if __name__ == "__main__":
    print(json.dumps(run_smoke(), indent=2))
