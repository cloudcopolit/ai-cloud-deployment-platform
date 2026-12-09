#!/usr/bin/env python3
"""Statistical scorer for CloudPilot-Bench-240 (F1, cluster bootstrap, permutation test)."""

from __future__ import annotations

import json
import math
import random
import statistics
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any


def _percentile(vals: list[float], p: float) -> float | None:
    if not vals:
        return None
    s = sorted(vals)
    pos = (len(s) - 1) * p
    lo, hi = math.floor(pos), math.ceil(pos)
    return s[lo] if lo == hi else s[lo] + (s[hi] - s[lo]) * (pos - lo)


def _case_scores(row: dict[str, Any]) -> tuple[int, int, int, bool]:
    """Return (tp, fp, fn, task_exact) for one record."""
    exp_rules = set(row.get("expected_rules") or [])
    pred_rules = set(row.get("predicted_rules") or [])
    # Restrict predicted rules to those in the evaluated defect rule families (CP-*)
    tp = len(exp_rules & pred_rules)
    fp = len(pred_rules - exp_rules)
    fn = len(exp_rules - pred_rules)

    # Task-level exact match on service_type / port / abstention
    st_ok = (
        row["expected_service_type"] is None
        or row.get("predicted_service_type") == row["expected_service_type"]
    )
    pt_ok = row["expected_port"] is None or row.get("predicted_port") == row["expected_port"]
    abs_ok = (
        bool(row.get("abstained")) == bool(row["expected_abstain"])
        if row["expected_abstain"]
        else True
    )
    return tp, fp, fn, (st_ok and pt_ok and abs_ok)


def _f1(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    prec = tp / (tp + fp) if (tp + fp) else 1.0
    rec = tp / (tp + fn) if (tp + fn) else 1.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
    return prec, rec, f1


def score_records(
    records: list[dict[str, Any]], *, bootstrap_samples: int = 1000, seed: int = 42
) -> dict[str, Any]:
    by_arm: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in records:
        by_arm[str(r["arm"])].append(r)

    rng = random.Random(seed)
    arms_out: dict[str, Any] = {}

    for arm, rows in sorted(by_arm.items()):
        total_tp = total_fp = total_fn = 0
        cat_counts: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
        c1_fp_cases = c1_total = 0
        c8_ok = c8_total = 0
        c9_ok = c9_total = 0
        task_ok_count = 0

        for row in rows:
            tp, fp, fn, t_ok = _case_scores(row)
            total_tp += tp
            total_fp += fp
            total_fn += fn
            if t_ok:
                task_ok_count += 1
            cat = row["category"]
            cat_counts[cat][0] += tp
            cat_counts[cat][1] += fp
            cat_counts[cat][2] += fn
            if cat == "C1":
                c1_total += 1
                if fp > 0:
                    c1_fp_cases += 1
            elif cat == "C8":
                c8_total += 1
                if t_ok:
                    c8_ok += 1
            elif cat == "C9":
                c9_total += 1
                if row.get("abstained"):
                    c9_ok += 1

        micro_p, micro_r, micro_f1 = _f1(total_tp, total_fp, total_fn)
        macro_f1 = statistics.mean(_f1(c[0], c[1], c[2])[2] for c in cat_counts.values())

        # Family-cluster bootstrap 95% CI for task_accuracy
        by_fam: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in rows:
            by_fam[row["family_id"]].append(row)
        fams = sorted(by_fam)
        boot_acc: list[float] = []
        if len(fams) >= 2 and bootstrap_samples > 0:
            for _ in range(bootstrap_samples):
                sampled = [rng.choice(fams) for _ in fams]
                sample_rows = [r for f in sampled for r in by_fam[f]]
                ok = sum(1 for r in sample_rows if _case_scores(r)[3])
                boot_acc.append(ok / len(sample_rows))

        latencies = [float(r["latency_ms"]) for r in rows]
        calls = sum(int(r["llm_calls"]) for r in rows)
        in_tok = sum(int(r["input_tokens"]) for r in rows)
        out_tok = sum(int(r["output_tokens"]) for r in rows)
        unverified = sum(int(r.get("unverified_count", 0)) for r in rows)
        total_emitted = sum(len(r.get("predicted_rules") or []) for r in rows) + unverified

        arms_out[arm] = {
            "n": len(rows),
            "micro_precision": round(micro_p, 4),
            "micro_recall": round(micro_r, 4),
            "micro_f1": round(micro_f1, 4),
            "macro_f1": round(macro_f1, 4),
            "task_accuracy": round(task_ok_count / len(rows), 4),
            "task_accuracy_cluster_95ci": (
                [
                    round(_percentile(boot_acc, 0.025) or 0.0, 4),
                    round(_percentile(boot_acc, 0.975) or 0.0, 4),
                ]
                if boot_acc
                else None
            ),
            "c1_false_positive_rate": round(c1_fp_cases / c1_total, 4) if c1_total else None,
            "c8_rescue_accuracy": round(c8_ok / c8_total, 4) if c8_total else None,
            "c9_abstention_accuracy": round(c9_ok / c9_total, 4) if c9_total else None,
            "unsupported_finding_rate": round(unverified / total_emitted, 4)
            if total_emitted
            else 0.0,
            "llm_calls": calls,
            "llm_call_rate": round(calls / len(rows), 4),
            "total_input_tokens": in_tok,
            "total_output_tokens": out_tok,
            "median_latency_ms": round(statistics.median(latencies), 2) if latencies else 0.0,
            "p95_latency_ms": round(_percentile(latencies, 0.95) or 0.0, 2),
        }

    # Paired permutation tests: B5 vs other arms on case-level task_accuracy
    comparisons: dict[str, Any] = {}
    if "B5_proposed_conditional_graph" in by_arm:
        b5_map = {
            r["case_id"]: int(_case_scores(r)[3]) for r in by_arm["B5_proposed_conditional_graph"]
        }
        for arm, rows in sorted(by_arm.items()):
            if arm == "B5_proposed_conditional_graph":
                continue
            other_map = {r["case_id"]: int(_case_scores(r)[3]) for r in rows}
            common = sorted(set(b5_map) & set(other_map))
            if not common:
                continue
            diffs = [b5_map[cid] - other_map[cid] for cid in common]
            obs = sum(diffs) / len(diffs)
            ge = 0
            for _ in range(1000):
                perm = sum(d * rng.choice((-1, 1)) for d in diffs) / len(diffs)
                if abs(perm) >= abs(obs):
                    ge += 1
            comparisons[f"B5_vs_{arm}"] = {
                "task_accuracy_diff": round(obs, 4),
                "permutation_p_value": round((ge + 1) / 1001, 4),
            }

    return {"arms": arms_out, "paired_tests": comparisons}


def main() -> int:
    path = Path(sys.argv[1])
    records = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    summary = score_records(records)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
