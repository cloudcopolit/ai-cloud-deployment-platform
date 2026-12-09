#!/usr/bin/env python3
"""Evaluate selective LLM resolution from JSONL records (stdlib-only).

Required per record: case_id, repository, task, policy, gold,
deterministic_prediction, and final_prediction. Optional call accounting fields:
llm_call_attempted, llm_call_succeeded, llm_call_failed (or legacy llm_called).
Predictions are strings or integers; use null for unavailable/abstention.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any


def _correct(pred: Any, gold: Any) -> bool:
    return pred is not None and pred == gold


def _mean(values: list[float]) -> float | None:
    return statistics.mean(values) if values else None


def _safe_ratio(a: float, b: float) -> float | None:
    return a / b if b else None


def _call_status(record: dict[str, Any]) -> tuple[bool, bool, bool]:
    """Return attempted, succeeded, failed, supporting legacy records."""
    if "llm_call_attempted" in record:
        attempted = bool(record.get("llm_call_attempted"))
    else:
        attempted = bool(record.get("llm_called", False))

    if "llm_call_succeeded" in record:
        succeeded = bool(record.get("llm_call_succeeded"))
    else:
        # Legacy llm_called represented successful usage-counter increments.
        succeeded = bool(record.get("llm_called", False))

    if "llm_call_failed" in record:
        failed = bool(record.get("llm_call_failed"))
    else:
        failed = attempted and not succeeded

    # Do not silently accept contradictory accounting fields.
    if succeeded and not attempted:
        raise ValueError("llm_call_succeeded requires llm_call_attempted")
    if failed and not attempted:
        raise ValueError("llm_call_failed requires llm_call_attempted")
    if succeeded and failed:
        raise ValueError("an LLM call cannot be both successful and failed")
    return attempted, succeeded, failed


def evaluate(
    records: list[dict[str, Any]],
    bootstrap_samples: int = 1000,
    seed: int = 13,
) -> dict[str, Any]:
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        for key in (
            "case_id",
            "repository",
            "task",
            "policy",
            "gold",
            "deterministic_prediction",
            "final_prediction",
        ):
            if key not in record:
                raise ValueError(
                    f"record missing required field {key!r}: "
                    f"{record.get('case_id', '<unknown>')}"
                )
        groups[(str(record["policy"]), str(record["task"]))].append(record)

    out: dict[str, Any] = {"record_count": len(records), "groups": {}}
    rng = random.Random(seed)

    for (policy, task), rows in sorted(groups.items()):
        n = len(rows)
        det_correct = sum(
            _correct(row.get("deterministic_prediction"), row["gold"])
            for row in rows
        )
        final_correct = sum(
            _correct(row.get("final_prediction"), row["gold"])
            for row in rows
        )

        statuses = [_call_status(row) for row in rows]
        attempted = sum(status[0] for status in statuses)
        succeeded = sum(status[1] for status in statuses)
        failed = sum(status[2] for status in statuses)

        rescues = sum(
            not _correct(row.get("deterministic_prediction"), row["gold"])
            and _correct(row.get("final_prediction"), row["gold"])
            and status[0]
            for row, status in zip(rows, statuses)
        )
        harms = sum(
            _correct(row.get("deterministic_prediction"), row["gold"])
            and not _correct(row.get("final_prediction"), row["gold"])
            and status[0]
            for row, status in zip(rows, statuses)
        )
        det_errors = n - det_correct
        abstentions = sum(
            bool(row.get("abstained", False))
            or row.get("final_prediction") is None
            for row in rows
        )

        costs = [
            float(row["cost_usd"])
            for row in rows
            if row.get("cost_usd") is not None
        ]
        latencies = [
            float(row["latency_ms"])
            for row in rows
            if row.get("latency_ms") is not None
        ]
        input_tokens = [
            float(row["input_tokens"])
            for row in rows
            if row.get("input_tokens") is not None
        ]
        output_tokens = [
            float(row["output_tokens"])
            for row in rows
            if row.get("output_tokens") is not None
        ]

        evidence_type = [
            bool(row["evidence_valid_type"])
            for row in rows
            if row.get("evidence_valid_type") is not None
        ]
        evidence_port = [
            bool(row["evidence_valid_port"])
            for row in rows
            if row.get("evidence_valid_port") is not None
        ]
        # Backward compatibility for earlier records with only evidence_valid.
        legacy_evidence = [
            bool(row["evidence_valid"])
            for row in rows
            if row.get("evidence_valid") is not None
            and row.get("evidence_valid_type") is None
            and row.get("evidence_valid_port") is None
        ]
        evidence_for_task = (
            evidence_type if task == "service_type"
            else evidence_port if task == "port"
            else legacy_evidence
        )

        group = {
            "n": n,
            "deterministic_accuracy": _safe_ratio(det_correct, n),
            "final_accuracy": _safe_ratio(final_correct, n),
            "coverage": _safe_ratio(n - abstentions, n),
            "abstention_rate": _safe_ratio(abstentions, n),

            # LLM call accounting
            "llm_attempt_rate": _safe_ratio(attempted, n),
            "llm_call_rate": _safe_ratio(attempted, n),  # Legacy alias
            "llm_success_rate": _safe_ratio(succeeded, n),
            "llm_failure_rate": _safe_ratio(failed, n),
            "llm_call_attempts": attempted,
            "llm_successful_calls": succeeded,
            "llm_failed_calls": failed,

            # Prediction performance
            "deterministic_error_count": det_errors,
            "deterministic_correct_count": det_correct,
            "rescued_errors": rescues,
            "rescue_rate_over_deterministic_errors": _safe_ratio(
                rescues, det_errors
            ),
            "harmful_interventions": harms,
            "harm_rate_over_deterministic_correct_cases": _safe_ratio(
                harms, det_correct
            ),
            "rescue_precision_over_attempts": _safe_ratio(rescues, attempted),
            "rescue_precision_over_calls": _safe_ratio(
                rescues, attempted
            ),  # Legacy alias

            # Evidence validity
            "evidence_valid_rate": (
                _mean([float(value) for value in evidence_for_task])
                if evidence_for_task else None
            ),
            "evidence_valid_type_rate": (
                _mean([float(value) for value in evidence_type])
                if evidence_type else None
            ),
            "evidence_valid_port_rate": (
                _mean([float(value) for value in evidence_port])
                if evidence_port else None
            ),

            # Cost and performance
            "mean_cost_usd": _mean(costs),
            "total_cost_usd": sum(costs) if costs else None,
            "mean_latency_ms": _mean(latencies),
            "p95_latency_ms": _percentile(latencies, 0.95),
            "mean_input_tokens": _mean(input_tokens),
            "mean_output_tokens": _mean(output_tokens),
        }        # Repository-cluster bootstrap for final accuracy. Re-sample repositories,
        # not individual cases, to preserve within-repository clustering.
        by_repo: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in rows:
            by_repo[str(row["repository"])].append(row)
        repo_names = sorted(by_repo)
        boot: list[float] = []
        if len(repo_names) >= 2 and bootstrap_samples > 0:
            for _ in range(bootstrap_samples):
                sampled = [rng.choice(repo_names) for _ in repo_names]
                sample_rows = [row for repo in sampled for row in by_repo[repo]]
                accuracy = _safe_ratio(
                    sum(_correct(row.get("final_prediction"), row["gold"])
                        for row in sample_rows),
                    len(sample_rows),
                )
                if accuracy is not None:
                    boot.append(accuracy)

        group["repository_count"] = len(repo_names)
        group["final_accuracy_repository_cluster_bootstrap_95ci"] = (
            [_percentile(boot, 0.025), _percentile(boot, 0.975)] if boot else None  # type: ignore[assignment]
        )
        out["groups"][f"{policy}::{task}"] = group

    return out


def _percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    vals = sorted(values)
    pos = (len(vals) - 1) * p
    lo, hi = math.floor(pos), math.ceil(pos)
    if lo == hi:
        return vals[lo]
    return vals[lo] + (vals[hi] - vals[lo]) * (pos - lo)


def comparative_summary(results: dict[str, Any]) -> dict[str, Any]:
    """Summarize experimental arms across tasks using count-weighted totals."""
    arms: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "n": 0,
            "correct": 0,
            "attempts": 0,
            "successful_calls": 0,
            "failed_calls": 0,
            "rescues": 0,
            "harmful_interventions": 0,
            "cost": 0.0,
            "cost_records": 0,
            "latency": 0.0,
            "latency_records": 0,
        }
    )

    for group_name, group in results["groups"].items():
        arm, _task = group_name.split("::", 1)
        entry = arms[arm]
        entry["n"] += group["n"]
        entry["correct"] += (group["final_accuracy"] or 0) * group["n"]
        entry["attempts"] += group["llm_call_attempts"]
        entry["successful_calls"] += group["llm_successful_calls"]
        entry["failed_calls"] += group["llm_failed_calls"]
        entry["rescues"] += group["rescued_errors"]
        entry["harmful_interventions"] += group["harmful_interventions"]

        if group["total_cost_usd"] is not None:
            entry["cost"] += group["total_cost_usd"]
            entry["cost_records"] += group["n"]
        if group["mean_latency_ms"] is not None:
            entry["latency"] += group["mean_latency_ms"] * group["n"]
            entry["latency_records"] += group["n"]

    summary: dict[str, Any] = {}
    for arm, data in arms.items():
        n = data["n"]
        summary[arm] = {
            "n": n,
            "accuracy": data["correct"] / n if n else None,

            # LLM call accounting
            "llm_attempt_rate": _safe_ratio(data["attempts"], n),
            "llm_call_rate": _safe_ratio(data["attempts"], n),  # Legacy alias
            "llm_success_rate": _safe_ratio(data["successful_calls"], n),
            "llm_failure_rate": _safe_ratio(data["failed_calls"], n),
            "llm_call_attempts": data["attempts"],
            "llm_successful_calls": data["successful_calls"],
            "llm_failed_calls": data["failed_calls"],

            # Prediction outcomes
            "rescues": data["rescues"],
            "harmful_interventions": data["harmful_interventions"],

            # Cost and latency
            "total_cost_usd": data["cost"] if data["cost_records"] else None,
            "mean_latency_ms": (
                data["latency"] / data["latency_records"]
                if data["latency_records"] else None
            ),
        }
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("jsonl", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--bootstrap-samples", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=13)
    args = parser.parse_args()

    records = [
        json.loads(line)
        for line in args.jsonl.read_text().splitlines()
        if line.strip()
    ]
    result = evaluate(records, args.bootstrap_samples, args.seed)
    result["comparative_summary"] = comparative_summary(result)
    rendered = json.dumps(result, indent=2) + "\n"
    if args.out:
        args.out.write_text(rendered)
    else:
        print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
