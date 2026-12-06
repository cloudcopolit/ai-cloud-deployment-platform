#!/usr/bin/env python3
"""Run n=180 CloudPilot-Bench-360 live across 2 distinct LLM families (R=3 trials)."""

from __future__ import annotations

import json
import os
import statistics
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from cloudpilot_ai.baselines import run_arm  # noqa: E402
from cloudpilot_ai.intelligence import ArtifactCache  # noqa: E402
from cloudpilot_ai.llm.gateway import GatewayConfig, MultiProviderGateway  # noqa: E402
from eval.score_benchmark_240 import score_records  # noqa: E402
from tests.fakes import SHA, MemoryRepo  # noqa: E402

MODELS = [
    ("qwen/qwen3.8-27b", "Alibaba-Qwen3.8-27B"),
    ("openai/gpt-oss-120b", "OpenAI-GPT-OSS-120B"),
]


def _load_dotenv_if_needed() -> None:
    if os.getenv("GROQ_API_KEY"):
        return
    for env_path in (ROOT / ".env", ROOT.parent / ".env"):
        if not env_path.is_file():
            continue
        for raw in env_path.read_text().splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
        if os.getenv("GROQ_API_KEY"):
            return


def _groq_gateway(model_id: str) -> MultiProviderGateway:
    return MultiProviderGateway(
        GatewayConfig(
            priority=["groq"],
            keys={"groq": os.getenv("GROQ_API_KEY")},
            model_overrides={"groq": model_id},
        )
    )


def main() -> int:
    _load_dotenv_if_needed()
    if not os.getenv("GROQ_API_KEY"):
        raise RuntimeError("GROQ_API_KEY is required for live multi-model evaluation")
    cases_path = ROOT / "eval" / "benchmark_240" / "cases_360.jsonl"
    cases = [json.loads(line) for line in cases_path.read_text().splitlines() if line.strip()]
    test_cases = [c for c in cases if c["split"] == "test"]
    trials = 3

    all_summaries: dict[str, Any] = {}
    for model_id, family_label in MODELS:
        trial_metrics: list[dict[str, Any]] = []
        for trial_idx in range(1, trials + 1):
            cache = ArtifactCache()
            records: list[dict[str, Any]] = []
            c8_details: list[dict[str, Any]] = []
            for case in test_cases:
                gw = _groq_gateway(model_id)
                repo = MemoryRepo(case["files"])
                res = run_arm(
                    "B5_proposed_conditional_graph",
                    repo_name=case["case_id"].lower(),
                    commit_sha=SHA,
                    repository=repo,
                    llm=gw,
                    cache=cache,
                )
                if case["category"] == "C8":
                    c8_details.append(
                        {
                            "case_id": case["case_id"],
                            "expected_service_type": case["expected_service_type"],
                            "predicted_service_type": res.predicted_service_type,
                            "expected_port": case["expected_port"],
                            "predicted_port": res.predicted_port,
                            "abstained": res.abstained,
                            "llm_calls": res.llm_calls,
                            "errors": res.errors,
                        }
                    )
                records.append(
                    {
                        "case_id": case["case_id"],
                        "family_id": case["family_id"],
                        "category": case["category"],
                        "split": case["split"],
                        "arm": "B5_proposed_conditional_graph",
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
                    }
                )
                if res.llm_calls > 0:
                    time.sleep(0.35)
            scored = score_records(records, bootstrap_samples=200)["arms"][
                "B5_proposed_conditional_graph"
            ]
            scored["trial"] = trial_idx
            scored["c8_details"] = c8_details
            trial_metrics.append(scored)

        agg: dict[str, Any] = {"family": family_label, "model": model_id, "trials": trial_metrics}
        for key in (
            "micro_f1",
            "macro_f1",
            "task_accuracy",
            "c8_rescue_accuracy",
            "c9_abstention_accuracy",
            "unsupported_finding_rate",
            "llm_calls",
            "total_input_tokens",
            "total_output_tokens",
            "p95_latency_ms",
        ):
            vals = [float(t[key]) for t in trial_metrics]
            agg[f"{key}_mean"] = round(statistics.mean(vals), 4)
            agg[f"{key}_std"] = round(statistics.stdev(vals), 4) if len(vals) > 1 else 0.0
        all_summaries[model_id] = agg

    out_path = ROOT / "eval" / "benchmark_240" / "results_360_live_multimodel_r3.json"
    out_path.write_text(
        json.dumps(
            {"n_test": len(test_cases), "r_trials": trials, "models": all_summaries}, indent=2
        )
        + "\n"
    )
    print(
        json.dumps(
            {m: {k: v for k, v in d.items() if k != "trials"} for m, d in all_summaries.items()},
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
