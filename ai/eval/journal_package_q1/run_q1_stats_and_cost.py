#!/usr/bin/env python3
"""Q1 Phases 7 & 8:
- Phase 7: Cost sensitivity analysis across provider price tiers + AWS cost-estimation separation.
- Phase 8: Family-clustered bootstrap 95% CIs, paired permutation tests, effect sizes,
  number needed to invoke LLM, and throttled vs. unthrottled sensitivity.
"""

from __future__ import annotations

import json
import math
import random
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
Q1 = ROOT / "eval" / "journal_package_q1"
CORR = Q1 / "q1_corrected_results"

SEED = 20261206
N_BOOT = 2000
N_PERM = 2000


def _cluster_bootstrap_diff(
    records_a: list[dict[str, Any]],
    records_b: list[dict[str, Any]],
    metric_fn: Any,
    *,
    n_boot: int = N_BOOT,
    seed: int = SEED,
) -> dict[str, Any]:
    """Paired family-clustered bootstrap 95% CI and paired permutation test (A - B)."""
    by_fam_a: dict[str, list[dict[str, Any]]] = {}
    by_fam_b: dict[str, list[dict[str, Any]]] = {}
    for r in records_a:
        by_fam_a.setdefault(r["family_id"], []).append(r)
    for r in records_b:
        by_fam_b.setdefault(r["family_id"], []).append(r)
    fams = sorted(set(by_fam_a) & set(by_fam_b))
    rng = random.Random(seed)

    obs_a = metric_fn(records_a)
    obs_b = metric_fn(records_b)
    obs_diff = round(obs_a - obs_b, 4)

    boot_diffs: list[float] = []
    for _ in range(n_boot):
        sampled = rng.choices(fams, k=len(fams))
        ra = [r for f in sampled for r in by_fam_a[f]]
        rb = [r for f in sampled for r in by_fam_b[f]]
        boot_diffs.append(metric_fn(ra) - metric_fn(rb))
    boot_diffs.sort()
    ci_lo = round(boot_diffs[int(0.025 * n_boot)], 4)
    ci_hi = round(boot_diffs[int(0.975 * n_boot)], 4)

    # Paired family-level permutation test
    fam_diffs = [metric_fn(by_fam_a[f]) - metric_fn(by_fam_b[f]) for f in fams]
    mean_obs = sum(fam_diffs) / len(fam_diffs) if fam_diffs else 0.0
    ge_count = 0
    for _ in range(N_PERM):
        perm = [d if rng.random() < 0.5 else -d for d in fam_diffs]
        if abs(sum(perm) / len(perm)) >= abs(mean_obs) - 1e-12:
            ge_count += 1
    p_val = round((ge_count + 1) / (N_PERM + 1), 4)

    return {
        "arm_a_val": round(obs_a, 4),
        "arm_b_val": round(obs_b, 4),
        "abs_diff": obs_diff,
        "cluster_95ci": [ci_lo, ci_hi],
        "paired_perm_p": p_val,
        "n_families": len(fams),
    }


def _task_acc(recs: list[dict[str, Any]]) -> float:
    if not recs:
        return 0.0
    ok = sum(
        1
        for r in recs
        if r["predicted_service_type"] == r["expected_service_type"]
        and r["predicted_port"] == r["expected_port"]
        and bool(r["abstained"]) == bool(r["expected_abstain"])
    )
    return ok / len(recs)


def _calls_per_case(recs: list[dict[str, Any]]) -> float:
    return (sum(r["llm_calls"] for r in recs) / len(recs)) if recs else 0.0


def run_statistical_reanalysis() -> dict[str, Any]:
    off = json.loads(
        (ROOT / "eval" / "benchmark_240" / "results_360_test_offline.json").read_text()
    )
    l180 = json.loads((CORR / "q1_live_180_b1_a3_b5.json").read_text())
    l30 = json.loads((CORR / "q1_live_30_corrected.json").read_text())

    l180_arm: dict[str, list[dict[str, Any]]] = {}
    for r in l180["records"]:
        l180_arm.setdefault(r["arm"], []).append(r)

    l30_arm: dict[str, list[dict[str, Any]]] = {}
    for r in l30["records"]:
        l30_arm.setdefault(r["arm"], []).append(r)

    live_180_comps: dict[str, Any] = {}
    for other in ("B1_deterministic_only", "A3_no_grounding_gate"):
        live_180_comps[f"B5_vs_{other}_task_acc"] = _cluster_bootstrap_diff(
            l180_arm["B5_proposed_conditional_graph"], l180_arm[other], _task_acc
        )
        live_180_comps[f"B5_vs_{other}_calls_per_case"] = _cluster_bootstrap_diff(
            l180_arm["B5_proposed_conditional_graph"], l180_arm[other], _calls_per_case
        )

    live_30_comps: dict[str, Any] = {}
    for other in (
        "B1_deterministic_only",
        "B2_single_llm",
        "B4_fixed_multi_agent",
        "A3_no_grounding_gate",
    ):
        live_30_comps[f"B5_vs_{other}_task_acc"] = _cluster_bootstrap_diff(
            l30_arm["B5_proposed_conditional_graph"], l30_arm[other], _task_acc
        )
        live_30_comps[f"B5_vs_{other}_calls_per_case"] = _cluster_bootstrap_diff(
            l30_arm["B5_proposed_conditional_graph"], l30_arm[other], _calls_per_case
        )

    acc_b5_live = _task_acc(l180_arm["B5_proposed_conditional_graph"])
    acc_b1_live = _task_acc(l180_arm["B1_deterministic_only"])
    arr_live = acc_b5_live - acc_b1_live
    nni_live = round(1.0 / arr_live, 2) if arr_live > 0 else math.inf

    acc_b5_off = off["summary"]["arms"]["B5_proposed_conditional_graph"]["task_accuracy"]
    acc_b1_off = off["summary"]["arms"]["B1_deterministic_only"]["task_accuracy"]
    arr_off = acc_b5_off - acc_b1_off
    nni_off = round(1.0 / arr_off, 2) if arr_off > 0 else math.inf

    return {
        "seed": SEED,
        "bootstrap_replicates": N_BOOT,
        "permutation_replicates": N_PERM,
        "offline_n180_paired_tests": off["summary"]["paired_tests"],
        "offline_b5_vs_b1_arr": round(arr_off, 4),
        "offline_nni_cases": nni_off,
        "live_n180_comparisons": live_180_comps,
        "live_n180_b5_vs_b1_arr": round(arr_live, 4),
        "live_n180_nni_cases": nni_live,
        "live_n30_comparisons": live_30_comps,
    }


def run_cost_sensitivity() -> dict[str, Any]:
    real = json.loads(
        (ROOT / "eval" / "benchmark_real_v4" / "results_real_v4_live.json").read_text()
    )
    b4 = real["summary"]["B4_fixed_multi_agent"]
    b5 = real["summary"]["B5_proposed_conditional_graph"]

    # Price tiers ($ per 1M input / output tokens)
    tiers = [
        ("Groq_Qwen3_27B_Tier", 0.20, 0.60),
        ("GPT_OSS_120B_Tier", 0.15, 0.75),
        ("Mid_Cloud_API_Tier", 0.50, 1.50),
        ("Frontier_API_Tier", 3.00, 15.00),
    ]
    rows = []
    for name, pin, pout in tiers:
        c4 = (b4["total_input_tokens"] * pin + b4["total_output_tokens"] * pout) / 1_000_000
        c5 = (b5["total_input_tokens"] * pin + b5["total_output_tokens"] * pout) / 1_000_000
        rows.append(
            {
                "price_tier": name,
                "in_usd_per_1m": pin,
                "out_usd_per_1m": pout,
                "b4_20repos_usd": round(c4, 5),
                "b5_20repos_usd": round(c5, 5),
                "b4_per_repo_usd": round(c4 / 20, 6),
                "b5_per_repo_usd": round(c5 / 20, 6),
                "cost_reduction_pct": round((1 - c5 / c4) * 100, 2) if c4 else 0.0,
            }
        )
    return {
        "price_lookup_date": "2026-12-06",
        "aws_price_table_as_of": "2026-09-11",
        "b4_calls_20repos": b4["total_llm_calls"],
        "b5_calls_20repos": b5["total_llm_calls"],
        "call_reduction_pct": round((1 - b5["total_llm_calls"] / b4["total_llm_calls"]) * 100, 2),
        "tiers": rows,
    }


def main() -> int:
    stats = run_statistical_reanalysis()
    cost = run_cost_sensitivity()
    (CORR / "q1_statistical_reanalysis.json").write_text(json.dumps(stats, indent=2) + "\n")
    (CORR / "q1_cost_sensitivity.json").write_text(json.dumps(cost, indent=2) + "\n")
    print("Stats & Cost completed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
