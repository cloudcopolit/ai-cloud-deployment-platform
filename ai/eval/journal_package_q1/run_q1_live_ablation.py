#!/usr/bin/env python3
"""Q1 Phase 2 Live Ablation:
1. Corrected n=30 stratified 5-arm pilot (B1, B2, B4, A3, B5) with per-case gateway accounting.
2. Non-throttled n=180 live comparison (B1, A3, B5) on Groq qwen/qwen3.8-27b with 2.2s pacing.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
Q1 = ROOT / "eval" / "journal_package_q1"
CORR = Q1 / "q1_corrected_results"
CORR.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from cloudpilot_ai.baselines import run_arm  # noqa: E402
from cloudpilot_ai.intelligence import ArtifactCache  # noqa: E402
from cloudpilot_ai.llm.gateway import GatewayConfig, MultiProviderGateway  # noqa: E402
from eval.score_benchmark_240 import score_records  # noqa: E402
from tests.fakes import MemoryRepo  # noqa: E402

MODEL_ID = "qwen/qwen3.8-27b"


def _load_dotenv() -> None:
    if os.getenv("GROQ_API_KEY"):
        return
    for env_path in (ROOT / ".env", ROOT.parent / ".env"):
        if env_path.is_file():
            for raw in env_path.read_text().splitlines():
                line = raw.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def _gw() -> MultiProviderGateway:
    return MultiProviderGateway(
        GatewayConfig(
            priority=["groq"],
            keys={"groq": os.getenv("GROQ_API_KEY")},
            model_overrides={"groq": MODEL_ID},
        )
    )


def _run_suite(
    cases: list[dict[str, Any]],
    arms: list[str],
    *,
    sleep_s: float,
    commit_sha: str,
) -> dict[str, Any]:
    records: list[dict[str, Any]] = []
    for arm in arms:
        cache = ArtifactCache()
        for case in cases:
            gw = None if arm == "B1_deterministic_only" else _gw()
            repo = MemoryRepo(case["files"])
            res = run_arm(
                arm,  # type: ignore[arg-type]
                repo_name=case["case_id"].lower(),
                commit_sha=commit_sha,
                repository=repo,
                llm=gw,
                cache=cache,
            )
            records.append(
                {
                    "case_id": case["case_id"],
                    "family_id": case["family_id"],
                    "category": case["category"],
                    "split": case["split"],
                    "arm": arm,
                    "model": MODEL_ID if arm != "B1_deterministic_only" else "none",
                    "provider": "groq" if arm != "B1_deterministic_only" else "none",
                    "commit": commit_sha,
                    "expected_rules": case["expected_rules"],
                    "expected_service_type": case["expected_service_type"],
                    "expected_port": case["expected_port"],
                    "expected_abstain": case["expected_abstain"],
                    "predicted_rules": res.rule_ids,
                    "predicted_service_type": res.predicted_service_type,
                    "predicted_port": res.predicted_port,
                    "abstained": res.abstained,
                    "unverified_count": res.unverified_count,
                    "llm_calls": res.llm_calls,
                    "input_tokens": res.input_tokens,
                    "output_tokens": res.output_tokens,
                    "latency_ms": res.latency_ms,
                    "errors": res.errors,
                }
            )
            if res.llm_calls > 0 or res.errors:
                time.sleep(sleep_s)
    summary = score_records(records, bootstrap_samples=1000)
    return {
        "model": MODEL_ID,
        "provider": "groq",
        "commit": commit_sha,
        "n_cases": len(cases),
        "arms_evaluated": arms,
        "summary": summary,
        "records": records,
    }


def main() -> int:
    _load_dotenv()
    if not os.getenv("GROQ_API_KEY"):
        raise RuntimeError("GROQ_API_KEY missing")
    commit_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT).decode().strip()
    all_cases = [
        json.loads(line)
        for line in (ROOT / "eval" / "benchmark_240" / "cases_360.jsonl").read_text().splitlines()
        if line.strip()
    ]
    test_cases = [c for c in all_cases if c["split"] == "test"]

    # Stratified n=30 (first 3 per C1..C10)
    by_cat: dict[str, list[dict[str, Any]]] = {}
    for c in test_cases:
        by_cat.setdefault(c["category"], []).append(c)
    pilot_30 = [c for cat in sorted(by_cat) for c in by_cat[cat][:3]]

    pilot_out = _run_suite(
        pilot_30,
        [
            "B1_deterministic_only",
            "B2_single_llm",
            "B4_fixed_multi_agent",
            "A3_no_grounding_gate",
            "B5_proposed_conditional_graph",
        ],
        sleep_s=1.2,
        commit_sha=commit_sha,
    )
    (CORR / "q1_live_30_corrected.json").write_text(json.dumps(pilot_out, indent=2) + "\n")

    full_out = _run_suite(
        test_cases,
        [
            "B1_deterministic_only",
            "A3_no_grounding_gate",
            "B5_proposed_conditional_graph",
        ],
        sleep_s=2.0,
        commit_sha=commit_sha,
    )
    (CORR / "q1_live_180_b1_a3_b5.json").write_text(json.dumps(full_out, indent=2) + "\n")
    print(
        "Pilot 30 arms:",
        {k: (v["task_accuracy"], v["llm_calls"]) for k, v in pilot_out["summary"]["arms"].items()},
    )
    print(
        "Full 180 arms:",
        {
            k: (v["task_accuracy"], v["c8_rescue_accuracy"], v["llm_calls"])
            for k, v in full_out["summary"]["arms"].items()
        },
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
